# OptiBot Mini-Clone

Scrapes the OptiSigns help center, normalizes articles to Markdown, loads them into a
Gemini File Search store via API, and keeps it in sync with a daily Dockerized job.

## Setup
```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.sample .env                                  # add your GEMINI_API_KEY
```

## Run locally
```bash
python main.py                    # scrape -> detect changes -> upload delta
python ask.py "How do I add a YouTube video?"
docker build -t optibot-job . && docker run --rm -e API_KEY=... optibot-job   # exits 0
```

## How it works
- **Scrape** (`scraper.py`): uses the Zendesk Help Center API (all pages, 399 articles) instead of
  crawling HTML, so nav/ads are never fetched. HTML is cleaned (scripts, iframes -> links,
  Zendesk callout tables -> blockquotes, shared footer removed) and converted with `markdownify`.
  Headings, lists, code blocks and in-page `#anchors` are preserved; other relative links/images are
  made absolute. Each file starts with `Article URL:` for citations.
- **Chunking** (`uploader.py`): 500 tokens/chunk, 50 overlap. Support articles are short step lists
  where one `##` section is ~200–600 tokens, so a chunk holds about one section and overlap keeps a
  step from being split. Each document's `display_name` is the article URL, so every chunk carries
  its source for citation. Gemini doesn't report chunk counts, so logs show an estimate.
- **Delta** (`main.py`): each document stores a SHA-256 of its Markdown in `custom_metadata`.
  New URL -> added; hash changed -> re-upload, then delete old (no gap); same -> skipped;
  gone from Zendesk -> removed (guarded against partial scrapes). State lives in the store,
  so the container needs no disk. Uploads run 5 in parallel with retries.

## Daily job
GitHub Actions builds the Dockerfile and runs it daily at 02:17 UTC.
**Logs:** https://github.com/Zedhuynh0210/kb-sync-bot/actions/workflows/daily-sync.yml
(each run shows added/updated/skipped in its summary; `last_run.json` is attached as an artifact).

## Sample answers
![Answer with cited URL](docs/screenshot.png)
![Out-of-scope question refused](docs/out-of-scope.png)

## Notes
- Chose Gemini (File Search) over OpenAI: the OpenAI Assistants API was shut down in Aug 2026.
- Sanity check is run through `ask.py` with the system prompt verbatim.