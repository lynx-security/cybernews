# CyberNews

CyberNews collects offensive security news from multiple sources, scores relevance, and generates a static HTML site for GitHub Pages.

## Branch setup

- `main`: Python code and workflow
- `page`: published website content
- Domain: `cybernews.lynx-security.study`

## Quick start (local)

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python -m app.main init
python -m app.main run-once
python generate_html.py
```

Generated site files:

- `site/index.html`
- `site/feed.json`
- `site/CNAME`

## Data growth behavior

News is not replaced every day.

- Latest snapshot: `data/output/latest.json`
- Per-day snapshot: `data/output/daily_YYYY-MM-DD.json`
- Full history (append over time): `data/output/history.json`

If the workflow runs again on the same date, that date is updated (not duplicated). Different dates are kept and shown on the site.
