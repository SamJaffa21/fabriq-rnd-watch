#!/usr/bin/env python3
"""Daily change check for R&D watch.

Reads sources.tsv, fetches each source, and compares it with the copy saved
in state/ on the last run. Writes what is new to runs/YYYY-MM-DD-changes.json:
new links (documents, news items, feed entries) and new lines of page text.

It only detects. Deciding what matters, and alerting, is the agent's job.

Usage: python3 -I tools/check.py <repo-root> [--baseline]
  --baseline  save state without reporting anything as new (first run, or
              after adding a source).
"""
import datetime as dt
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import urljoin, urldefrag

MAX_BYTES = 8_000_000
SKIP_LINK = re.compile(
    r"^(mailto:|tel:|javascript:)|/(login|cas/login|user/login|search)\b|"
    r"\.(css|js|png|jpe?g|gif|svg|ico|woff2?)(\?|$)",
    re.I,
)


class LinkText(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.links = {}
        self.text = []
        self._href = None
        self._anchor = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self._skip += 1
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self._href = urldefrag(urljoin(self.base, href.strip()))[0]
                self._anchor = []
        if tag in ("p", "li", "tr", "h1", "h2", "h3", "h4", "div", "br", "td"):
            self.text.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg") and self._skip:
            self._skip -= 1
        if tag == "a" and self._href:
            title = " ".join("".join(self._anchor).split())
            if not SKIP_LINK.search(self._href):
                old = self.links.get(self._href, "")
                if len(title) > len(old):
                    self.links[self._href] = title[:300]
            self._href = None

    def handle_data(self, data):
        if self._skip:
            return
        self.text.append(data)
        if self._href:
            self._anchor.append(data)


def fetch(url):
    """Plain curl with its own client name. No browser imitation."""
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "body")
        r = subprocess.run(
            ["curl", "-sSL", "--max-time", "45", "--max-filesize", str(MAX_BYTES),
             "-o", out, "-w", "%{http_code} %{content_type}", url],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            return None, None, (r.stderr.strip() or f"curl exit {r.returncode}")[:300]
        code, _, ctype = r.stdout.partition(" ")
        body = open(out, "rb").read() if os.path.exists(out) else b""
        if code != "200":
            return None, None, f"HTTP {code}"
        return body, ctype.lower(), None


def parse_feed(body):
    root = ET.fromstring(body)
    items = {}
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue
        title = link = date = ""
        for c in el:
            ct = c.tag.split("}")[-1]
            if ct == "title":
                title = " ".join((c.text or "").split())
            elif ct == "link":
                link = c.get("href") or (c.text or "").strip()
            elif ct in ("pubDate", "published", "updated", "date") and not date:
                date = (c.text or "").strip()
        if link:
            items[link] = (title + (f" [{date}]" if date else ""))[:300]
    return items


TITLE_KEYS = ("title", "shortTitle", "name", "label")
ID_KEYS = ("url", "link", "href", "id", "reference")
DATE_KEYS = ("date", "publishedDate", "publicationDate", "modifiedDate",
             "lastModified", "startDate", "endDate", "feedbackEndDate")


def parse_json(body, page):
    """Pull items out of an API reply: any object with a title and an id or link."""
    items = {}

    def walk(o):
        if isinstance(o, dict):
            title = next((o[k] for k in TITLE_KEYS if isinstance(o.get(k), str)), None)
            key = next((o[k] for k in ID_KEYS if isinstance(o.get(k), (str, int))), None)
            if title and key is not None:
                if str(key).startswith("http"):
                    link = str(key)
                elif "better-regulation/brpapi" in page and isinstance(o.get("id"), (int, float)):
                    link = ("https://ec.europa.eu/info/law/better-regulation/"
                            f"have-your-say/initiatives/{int(o['id'])}_en")
                else:
                    link = f"{page}#item={key}"
                # A stage change (for example a consultation opening) makes a
                # new link, so it is reported as new.
                status = next((o[k] for k in ("currentStatuses", "status", "stage")
                               if o.get(k)), None)
                if status is not None:
                    tag = hashlib.sha256(json.dumps(status, sort_keys=True)
                                         .encode()).hexdigest()[:10]
                    link = f"{link}#status={tag}"
                dates = [f"{k}={o[k]}" for k in DATE_KEYS if isinstance(o.get(k), str)]
                items[link] = (" ".join(title.split()) +
                               (f" [{', '.join(dates)}]" if dates else ""))[:300]
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(json.loads(body))
    return items


def page_lines(text):
    lines = []
    for ln in html.unescape("".join(text)).splitlines():
        ln = " ".join(ln.split())
        if 12 <= len(ln) <= 600:
            lines.append(ln)
    return lines


def load_sources(root):
    rows = []
    with open(os.path.join(root, "sources.tsv"), encoding="utf-8") as f:
        for ln in f:
            if not ln.strip() or ln.startswith("#"):
                continue
            parts = ln.rstrip("\n").split("\t")
            if parts[0] == "id":
                continue
            sid, area, name, method, url = (parts + [""] * 5)[:5]
            rows.append(dict(id=sid, area=area, name=name, method=method, url=url))
    return rows


def main():
    root = sys.argv[1]
    baseline = "--baseline" in sys.argv
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    state_dir = os.path.join(root, "state")
    os.makedirs(state_dir, exist_ok=True)
    report = {"date": today, "baseline": baseline, "sources": [], "changes": []}

    for s in load_sources(root):
        st_path = os.path.join(state_dir, f"{s['id']}.json")
        prev = json.load(open(st_path)) if os.path.exists(st_path) else None
        body, ctype, err = fetch(s["url"])
        entry = {"id": s["id"], "name": s["name"], "url": s["url"]}
        if err:
            entry["status"] = f"failed: {err}"
            report["sources"].append(entry)
            continue
        try:
            if s["method"] == "json" or "json" in (ctype or ""):
                links, lines = parse_json(body, s["url"]), []
            elif s["method"] == "feed":
                links, lines = parse_feed(body), []
            else:
                p = LinkText(s["url"])
                p.feed(body.decode("utf-8", "replace"))
                links, lines = p.links, page_lines(p.text)
        except Exception as e:  # garbled page must not look like "nothing new"
            entry["status"] = f"failed: could not parse ({type(e).__name__})"
            report["sources"].append(entry)
            continue
        if not links and not lines:
            entry["status"] = "failed: empty page (may need a script to load)"
            report["sources"].append(entry)
            continue

        new_links, new_lines = {}, []
        if prev is not None and not baseline:
            new_links = {u: t for u, t in links.items() if u not in prev["links"]}
            seen = set(prev.get("lines", []))
            new_lines = [ln for ln in lines if ln not in seen][:40]
        first = prev is None
        entry["status"] = "baseline saved" if (first or baseline) else "read"
        entry["links"] = len(links)
        entry["new_links"] = len(new_links)
        entry["new_lines"] = len(new_lines)
        report["sources"].append(entry)
        if new_links or new_lines:
            report["changes"].append({
                "source_id": s["id"], "source": s["name"], "area": s["area"],
                "page": s["url"],
                "new_links": [{"url": u, "title": t} for u, t in new_links.items()],
                "new_text": new_lines,
            })

        # Keep every link ever seen, so a link that drops off and comes back
        # is not reported again. Text lines are kept as of today.
        kept = dict(prev["links"]) if prev else {}
        kept.update(links)
        json.dump({
            "url": s["url"], "checked": today,
            "hash": hashlib.sha256(body).hexdigest(),
            "links": kept, "lines": lines,
        }, open(st_path, "w"), indent=0, ensure_ascii=False, sort_keys=True)

    os.makedirs(os.path.join(root, "runs"), exist_ok=True)
    out = os.path.join(root, "runs", f"{today}-changes.json")
    json.dump(report, open(out, "w"), indent=1, ensure_ascii=False)
    failed = [x for x in report["sources"] if x["status"].startswith("failed")]
    print(f"{len(report['sources'])} sources, {len(failed)} failed, "
          f"{len(report['changes'])} with changes -> {out}")
    for x in failed:
        print(f"FAILED {x['id']}: {x['status']}")


if __name__ == "__main__":
    main()
