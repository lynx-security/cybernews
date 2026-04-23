"""JSON output generator."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import settings
from app.models import Story


class JSONOutput:
    """Generate JSON output files."""

    def __init__(self):
        self.output_dir = settings.output_dir

    async def save(
        self,
        top_stories: list[Story],
        immediate_attention: list[Any],
        trending_topics: list[tuple],
        recurring_cves: list[tuple],
        exploitable: list[dict],
        stats: dict,
    ) -> dict[str, Any]:
        """Save daily digest as JSON."""
        date_str = datetime.now(UTC).strftime("%Y-%m-%d")

        data = {
            "generated_at": datetime.now(UTC).isoformat(),
            "date": date_str,
            "stats": stats,
            "immediate_attention": [
                self._item_to_dict(item) for item in immediate_attention[:10]
            ],
            "top_stories": [self._story_to_dict(s) for s in top_stories],
            "trending_topics": [
                {"topic": t, "mentions": c} for t, c in trending_topics
            ],
            "recurring_cves": [{"cve": c, "mentions": m} for c, m in recurring_cves],
            "exploitable_vulnerabilities": exploitable[:20],
        }

        # Save daily file
        output_file = self.output_dir / f"daily_{date_str}.json"
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)

        # Save latest file (overwritten each run)
        latest_file = self.output_dir / "latest.json"
        with open(latest_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)

        self._upsert_history(data)
        return data

    def _upsert_history(self, daily_data: dict[str, Any]) -> None:
        """Append new day to history while replacing same-date reruns."""
        history_file = self.output_dir / "history.json"
        history: dict[str, Any]

        if history_file.exists():
            with open(history_file, "r", encoding="utf-8") as f:
                history = json.load(f)
        else:
            history = {
                "project": settings.site_name,
                "domain": settings.site_domain,
                "days": [],
            }

        days = [d for d in history.get("days", []) if d.get("date") != daily_data["date"]]
        days.append(daily_data)
        days.sort(key=lambda item: item.get("date", ""))

        history["project"] = settings.site_name
        history["domain"] = settings.site_domain
        history["updated_at"] = datetime.now(UTC).isoformat()
        history["days"] = days

        with open(history_file, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2, default=str)

    def _story_to_dict(self, story: Story) -> dict:
        """Convert story to dictionary."""
        return {
            "id": story.id,
            "title": story.title,
            "url": story.url,
            "source": story.source_name,
            "source_category": story.source_category,
            "published_date": story.published_date.isoformat() if story.published_date else None,
            "summary": story.summary,
            "ai_summary": story.ai_summary,
            "why_matters": story.why_matters,
            "relevance_score": story.relevance_score,
            "risk_level": story.risk_level.value,
            "tags": story.tags,
            "matched_keywords": story.matched_keywords,
        }

    def _item_to_dict(self, item: Any) -> dict:
        """Convert scored item to dictionary."""
        story = item.article if hasattr(item, 'article') else item
        return {
            "title": story.title,
            "url": story.url,
            "source": story.source_name,
            "relevance_score": item.relevance_score if hasattr(item, 'relevance_score') else story.relevance_score,
            "risk_level": item.risk_level.value if hasattr(item, 'risk_level') else story.risk_level.value,
            "tags": item.tags if hasattr(item, 'tags') else story.tags,
            "why_matters": item.why_matters if hasattr(item, 'why_matters') else story.why_matters,
        }
