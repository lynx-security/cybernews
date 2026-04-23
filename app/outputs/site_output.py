"""Static site output for GitHub Pages."""

import html
import json
from pathlib import Path
from typing import Any

from app.config import settings


class SiteOutput:
    """Build a modern static HTML page from historical JSON output."""

    def __init__(self) -> None:
        self.output_dir = settings.output_dir
        self.site_dir = settings.site_output_dir

    def build(self) -> None:
        """Build `site/index.html` and related GitHub Pages files."""
        history = self._read_json(self.output_dir / "history.json", {"days": []})
        latest = self._read_json(self.output_dir / "latest.json", {})

        self.site_dir.mkdir(parents=True, exist_ok=True)
        (self.site_dir / "index.html").write_text(
            self._render_html(history, latest),
            encoding="utf-8",
        )
        (self.site_dir / "feed.json").write_text(
            json.dumps(history, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        (self.site_dir / "CNAME").write_text(f"{settings.site_domain}\n", encoding="utf-8")
        (self.site_dir / ".nojekyll").write_text("", encoding="utf-8")

    def _read_json(self, path: Path, default: dict[str, Any]) -> dict[str, Any]:
        if not path.exists():
            return default
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _render_html(self, history: dict[str, Any], latest: dict[str, Any]) -> str:
        days = list(reversed(history.get("days", [])))
        total_stories = sum(len(day.get("top_stories", [])) for day in days)
        critical_today = sum(
            1 for s in latest.get("top_stories", []) if s.get("risk_level") == "critical"
        )
        latest_date = latest.get("date", "n/a")
        updated_at = history.get("updated_at", latest.get("generated_at", "n/a"))

        day_sections = "\n".join(self._render_day(day) for day in days) or (
            "<p class='empty'>No news snapshots yet. Run the aggregator first.</p>"
        )

        return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{html.escape(settings.site_name)} | Offensive Security Digest</title>
  <meta name="description" content="Daily offensive security intelligence feed for {html.escape(settings.site_name)}." />
  <style>
    :root {{
      --bg: #0b1020;
      --panel: #10182d;
      --text: #e6ebff;
      --muted: #a4b0d6;
      --accent: #4f8cff;
      --critical: #ff4d67;
      --high: #ff9b43;
      --medium: #ffd166;
      --low: #3ddc97;
      --border: #23304f;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: Inter, Segoe UI, Roboto, system-ui, -apple-system, sans-serif;
      color: var(--text);
      background: radial-gradient(circle at top, #111a33, var(--bg) 60%);
      line-height: 1.5;
    }}
    .wrap {{ max-width: 1100px; margin: 0 auto; padding: 24px; }}
    .hero {{
      border: 1px solid var(--border);
      border-radius: 16px;
      background: linear-gradient(135deg, rgba(79,140,255,.15), rgba(16,24,45,.85));
      padding: 24px;
      margin-bottom: 20px;
    }}
    h1 {{ margin: 0 0 8px; font-size: 2rem; }}
    .sub {{ color: var(--muted); margin: 0; }}
    .stats {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
      gap: 12px;
      margin-top: 18px;
    }}
    .stat {{
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 12px;
    }}
    .stat .n {{ font-size: 1.5rem; font-weight: 700; }}
    .controls {{
      position: sticky;
      top: 0;
      z-index: 5;
      display: flex;
      gap: 10px;
      padding: 12px 0;
      backdrop-filter: blur(8px);
    }}
    input {{
      flex: 1;
      background: #0d1427;
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 10px 12px;
    }}
    .day {{
      margin: 18px 0;
      border: 1px solid var(--border);
      border-radius: 14px;
      overflow: hidden;
      background: #0d1427;
    }}
    .day-head {{
      padding: 14px 16px;
      display: flex;
      justify-content: space-between;
      gap: 12px;
      border-bottom: 1px solid var(--border);
      background: #111a33;
    }}
    .stories {{ padding: 12px; display: grid; gap: 10px; }}
    .story {{
      border: 1px solid var(--border);
      border-left: 4px solid var(--accent);
      background: var(--panel);
      border-radius: 10px;
      padding: 12px;
    }}
    .story[data-risk='critical'] {{ border-left-color: var(--critical); }}
    .story[data-risk='high'] {{ border-left-color: var(--high); }}
    .story[data-risk='medium'] {{ border-left-color: var(--medium); }}
    .story[data-risk='low'] {{ border-left-color: var(--low); }}
    .meta {{ color: var(--muted); font-size: .9rem; margin-top: 4px; }}
    .why {{ margin: 8px 0 0; color: #c9d5ff; }}
    a {{ color: #8ab4ff; text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    .empty {{ color: var(--muted); padding: 20px 0; }}
    footer {{ color: var(--muted); text-align: center; padding: 28px 0 10px; font-size: .92rem; }}
  </style>
</head>
<body>
  <div class="wrap">
    <section class="hero">
      <h1>{html.escape(settings.site_name)} Digest</h1>
      <p class="sub">Domain: {html.escape(settings.site_domain)} | Updated: {html.escape(str(updated_at))}</p>
      <div class="stats">
        <div class="stat"><div class="n">{len(days)}</div><div>Tracked days</div></div>
        <div class="stat"><div class="n">{total_stories}</div><div>Total stories</div></div>
        <div class="stat"><div class="n">{critical_today}</div><div>Critical today</div></div>
        <div class="stat"><div class="n">{html.escape(str(latest_date))}</div><div>Latest snapshot</div></div>
      </div>
    </section>

    <div class="controls">
      <input id="search" placeholder="Search title, source, tag, CVE..." />
    </div>

    <main id="feed">{day_sections}</main>
    <footer>Built for offensive security monitoring. Data file: <code>feed.json</code></footer>
  </div>
  <script>
    const q = document.getElementById('search');
    q.addEventListener('input', () => {{
      const v = q.value.trim().toLowerCase();
      document.querySelectorAll('.story').forEach((el) => {{
        const text = el.getAttribute('data-text') || '';
        el.style.display = text.includes(v) ? '' : 'none';
      }});
    }});
  </script>
</body>
</html>
"""

    def _render_day(self, day: dict[str, Any]) -> str:
        stories = day.get("top_stories", [])
        cards = "\n".join(self._render_story(story) for story in stories)
        return (
            "<section class='day'>"
            f"<header class='day-head'><strong>{html.escape(day.get('date', 'n/a'))}</strong>"
            f"<span>{len(stories)} stories</span></header>"
            f"<div class='stories'>{cards}</div>"
            "</section>"
        )

    def _render_story(self, story: dict[str, Any]) -> str:
        title = html.escape(story.get("title", "Untitled"))
        url = html.escape(story.get("url", "#"))
        source = html.escape(story.get("source", "Unknown source"))
        risk = html.escape(story.get("risk_level", "low"))
        score = float(story.get("relevance_score", 0.0))
        summary = html.escape(story.get("summary", "") or "")
        why = html.escape(story.get("why_matters", "") or "")
        tags = [str(t) for t in story.get("tags", [])][:5]
        tags_text = ", ".join(tags)
        searchable = html.escape(
            " ".join([title, source, risk, summary, why, tags_text]).lower(),
            quote=True,
        )

        return (
            f"<article class='story' data-risk='{risk}' data-text='{searchable}'>"
            f"<h3><a href='{url}' target='_blank' rel='noreferrer'>{title}</a></h3>"
            f"<div class='meta'>Risk: {risk.upper()} | Score: {score:.1f} | Source: {source}</div>"
            + (f"<p>{summary}</p>" if summary else "")
            + (f"<p class='why'>{why}</p>" if why else "")
            + (f"<div class='meta'>Tags: {html.escape(tags_text)}</div>" if tags_text else "")
            + "</article>"
        )
