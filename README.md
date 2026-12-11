# fabriq R&D watch - daily check

The daily part of R&D watch. Each weekday morning a scheduled cloud task checks the original regulatory sources for the EU and the UK. If something new and relevant has appeared, it sends Sam a Pumble DM the same day. The Saturday R&D watch scan on Sam's Mac pulls this repo and reads `alerts.tsv` as leads for the weekly industry watch PDF.

It exists because news feeds and trade press report on a document days after it appears. The JRC textiles final draft (7 Dec 2026, pre-publication) reached the team through a colleague first. This check watches the sources themselves.

No secrets live in this repo. The Pumble webhook URL is the environment variable `PUMBLE_DM_WEBHOOK_URL`, set in the cloud environment's settings.

| File | What it is |
|---|---|
| `RUN.md` | What the daily task does, step by step. Edit this to change its behaviour. |
| `sources.tsv` | The sources it watches. Add a row to watch something new. |
| `tools/check.py` | Fetches each source and lists what is new since the last run. It only detects; the task decides what matters. |
| `state/` | Each source as it looked on the last run. Do not edit by hand. |
| `alerts.tsv` | Every alert sent, one per line: `collected_on, published, source, title, link, stage, topic`. The first five columns match R&D watch's `inbox.tsv`. |
| `runs/` | One log per run: every source with its status, what was alerted and what was dropped, and why. |

## What gets an alert

Anything new from a watched source that touches clothing, textiles, footwear, accessories or consumer green claims, at any stage:

- Studies and drafts: JRC preparatory study milestones, working documents, final drafts, including pre-publication files.
- Consultations and calls for evidence.
- Proposals, committee votes, adopted acts, Official Journal publication, dates of application.
- Chemicals: new Candidate List (SVHC) entries, restriction intentions, Annex XVII changes.
- Standards: new or adopted standards for textiles, DPP or claims.
- UK: consultations, government responses, statutory instruments, UK REACH and product safety changes.

Explainers that point to a new official document are followed back to that document; the alert links the document itself.

## What counts as a failure

A source that cannot be read is a failure, not a quiet day. The task DMs Sam a one-line coverage warning when any source fails, so a gap never looks like "nothing new".

## Known gaps

| Source | Why it is not watched daily | Covered instead by |
|---|---|---|
| ECHA (Candidate List, restriction intentions, news) | Its firewall blocks automated readers (403). No workaround is used. | Have Your Say "REACH" search and the Official Journal feed for Annex XVII changes. The Saturday R&D watch scan checks ECHA by its own route. |
| EUR-Lex search pages | Return a bot check (HTTP 202) to automated readers. | The Official Journal L feed, which lists every new act. |
| Commission ESPR page | The address moved (404). | Have Your Say "ecodesign" search, which shows each ESPR act as it moves through its stages. |
