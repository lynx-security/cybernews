"""Trending topics and CVE tracking."""

import re
from collections import Counter
from datetime import datetime, timedelta
from typing import Optional

from app.db import StoryRepository
from app.utils.logging import get_logger

logger = get_logger(__name__)


class TrendingAnalyzer:
    """Analyze trending topics and recurring CVEs."""

    def __init__(self):
        self.cve_pattern = re.compile(r'CVE-\d{4}-\d{4,}', re.IGNORECASE)

    async def get_trending_topics(
        self,
        story_repo: StoryRepository,
        days: int = 30,
        top_n: int = 20,
    ) -> list[tuple[str, int]]:
        """Get trending topics from recent stories."""
        from datetime import datetime, timedelta

        cutoff = datetime.utcnow() - timedelta(days=days)

        # Get recent stories
        stories = await story_repo.get_top_stories(limit=500, min_score=25)

        # Extract keywords
        all_keywords: list[str] = []
        for story in stories:
            if story.matched_keywords:
                all_keywords.extend(story.matched_keywords.keys())

        # Count occurrences
        counter = Counter(all_keywords)
        return counter.most_common(top_n)

    async def get_recurring_cves(
        self,
        story_repo: StoryRepository,
        days: int = 30,
    ) -> list[tuple[str, int]]:
        """Get CVEs mentioned multiple times."""
        cve_mentions = await story_repo.get_cve_mentions(days=days)

        # Count by CVE ID
        cve_counts: dict[str, int] = {}
        for mention in cve_mentions:
            cve_id = mention.cve_id.upper()
            cve_counts[cve_id] = cve_counts.get(cve_id, 0) + mention.mention_count

        # Return CVEs mentioned more than once, sorted by count
        recurring = [(cve, count) for cve, count in cve_counts.items() if count > 1]
        return sorted(recurring, key=lambda x: x[1], reverse=True)

    async def get_exploitable_vulnerabilities(
        self,
        story_repo: StoryRepository,
        days: int = 30,
    ) -> list[dict]:
        """Get vulnerabilities with high exploitation potential."""
        stories = await story_repo.get_top_stories(limit=100, min_score=50)

        exploitable = []
        for story in stories:
            # Check for exploit indicators
            text = f"{story.title} {story.summary or ''}".lower()

            exploit_indicators = [
                "rce", "remote code execution", "command injection",
                "sql injection", "ssrf", "xxe", "deserialization",
                "privilege escalation", "authentication bypass",
                "default credentials", "exploit code", "poc", "proof of concept",
                "weaponized", "actively exploited", "in the wild",
            ]

            indicators_found = [i for i in exploit_indicators if i in text]

            # Extract CVEs
            cves = self.cve_pattern.findall(text)

            if indicators_found or cves:
                exploitable.append({
                    "id": story.id,
                    "title": story.title,
                    "url": story.url,
                    "relevance_score": story.relevance_score,
                    "risk_level": story.risk_level.value,
                    "cves": [c.upper() for c in cves],
                    "exploit_indicators": indicators_found,
                    "source": story.source_name,
                })

        # Sort by relevance score
        exploitable.sort(key=lambda x: x["relevance_score"], reverse=True)
        return exploitable[:20]

    def extract_cves_from_text(self, text: str) -> list[str]:
        """Extract CVE IDs from text."""
        return [c.upper() for c in self.cve_pattern.findall(text)]

    async def generate_daily_stats(
        self,
        story_repo: StoryRepository,
    ) -> dict:
        """Generate daily statistics."""
        today = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

        # Get today's stories
        stories = await story_repo.get_stories_by_date(today, limit=100)

        stats = {
            "date": today.isoformat(),
            "total_stories": len(stories),
            "by_source": {},
            "by_risk_level": {},
            "top_keywords": [],
            "cves_mentioned": [],
        }

        # Count by source and risk level
        all_keywords: list[str] = []
        all_cves: list[str] = []

        for story in stories:
            # By source
            stats["by_source"][story.source_name] = (
                stats["by_source"].get(story.source_name, 0) + 1
            )

            # By risk level
            level = story.risk_level.value
            stats["by_risk_level"][level] = stats["by_risk_level"].get(level, 0) + 1

            # Collect keywords
            if story.matched_keywords:
                all_keywords.extend(story.matched_keywords.keys())

            # Collect CVEs
            text = f"{story.title} {story.summary or ''}"
            all_cves.extend(self.extract_cves_from_text(text))

        # Top keywords
        keyword_counts = Counter(all_keywords)
        stats["top_keywords"] = keyword_counts.most_common(10)

        # Unique CVEs
        stats["cves_mentioned"] = list(set(all_cves))

        return stats
