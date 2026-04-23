"""Deduplication logic for articles."""

from dataclasses import dataclass
from typing import Optional

from thefuzz import fuzz

from app.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class DedupeResult:
    """Result of deduplication check."""

    is_duplicate: bool
    duplicate_of: Optional[str] = None  # ID of original story
    similarity_score: float = 0.0


class Deduplicator:
    """Deduplicate articles based on content similarity."""

    # Similarity threshold for considering articles duplicates
    TITLE_SIMILARITY_THRESHOLD = 85
    URL_NORMALIZATION_THRESHOLD = 95

    def __init__(self):
        self.seen_hashes: set[str] = set()
        self.seen_urls: dict[str, str] = {}  # normalized URL -> original URL

    def normalize_url(self, url: str) -> str:
        """Normalize URL for comparison."""
        # Remove common tracking parameters
        import re
        from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

        parsed = urlparse(url)

        # Remove common tracking params
        params_to_remove = [
            "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
            "fbclid", "gclid", "ref", "source", "medium",
        ]

        query_params = parse_qs(parsed.query)
        filtered_params = {
            k: v for k, v in query_params.items()
            if k.lower() not in params_to_remove
        }

        # Rebuild URL
        new_query = urlencode(filtered_params, doseq=True)
        normalized = urlunparse((
            parsed.scheme,
            parsed.netloc.lower().replace("www.", ""),
            parsed.path.rstrip("/"),
            parsed.params,
            new_query,
            "",  # Remove fragment
        ))

        return normalized

    def check_duplicate(
        self,
        title: str,
        content_hash: Optional[str],
        url: str,
        existing_stories: list[dict],
    ) -> DedupeResult:
        """Check if article is a duplicate of existing stories."""
        # Check content hash first (exact match)
        if content_hash and content_hash in self.seen_hashes:
            return DedupeResult(
                is_duplicate=True,
                duplicate_of=None,  # Would be looked up from DB
                similarity_score=100.0,
            )

        # Check normalized URL
        normalized_url = self.normalize_url(url)
        if normalized_url in self.seen_urls:
            return DedupeResult(
                is_duplicate=True,
                duplicate_of=None,
                similarity_score=100.0,
            )

        # Fuzzy title matching
        for story in existing_stories:
            # Title similarity
            title_sim = fuzz.ratio(title.lower(), story.get("title", "").lower())
            if title_sim >= self.TITLE_SIMILARITY_THRESHOLD:
                return DedupeResult(
                    is_duplicate=True,
                    duplicate_of=story.get("id"),
                    similarity_score=float(title_sim),
                )

            # URL similarity after normalization
            existing_normalized = self.normalize_url(story.get("url", ""))
            url_sim = fuzz.ratio(normalized_url, existing_normalized)
            if url_sim >= self.URL_NORMALIZATION_THRESHOLD:
                return DedupeResult(
                    is_duplicate=True,
                    duplicate_of=story.get("id"),
                    similarity_score=float(url_sim),
                )

        return DedupeResult(is_duplicate=False)

    def add_seen(self, content_hash: Optional[str], url: str) -> None:
        """Add article to seen set."""
        if content_hash:
            self.seen_hashes.add(content_hash)
        self.seen_urls[self.normalize_url(url)] = url

    async def deduplicate_batch(
        self,
        scored_items: list,
        story_repo,
    ) -> tuple[list, list]:
        """Deduplicate a batch of scored items against database."""
        unique_items = []
        duplicates = []

        # Get recent stories for comparison
        recent_stories = await story_repo.get_top_stories(
            limit=200,
            min_score=0,
        )
        existing_list = [
            {
                "id": s.id,
                "title": s.title,
                "url": s.url,
                "content_hash": s.content_hash,
            }
            for s in recent_stories
        ]

        for item in scored_items:
            article = item.article

            # Check for exact hash match in DB
            if article.content_hash:
                existing = await story_repo.get_story_by_hash(article.content_hash)
                if existing:
                    duplicates.append((item, existing.id))
                    continue

            # Check for URL match
            existing = await story_repo.get_story_by_url(article.url)
            if existing:
                duplicates.append((item, existing.id))
                continue

            # Fuzzy dedupe against recent stories
            result = self.check_duplicate(
                article.title,
                article.content_hash,
                article.url,
                existing_list,
            )

            if result.is_duplicate:
                duplicates.append((item, result.duplicate_of))
            else:
                unique_items.append(item)
                # Add to seen set
                self.add_seen(article.content_hash, article.url)
                existing_list.append({
                    "id": "pending",
                    "title": article.title,
                    "url": article.url,
                    "content_hash": article.content_hash,
                })

        logger.info(
            f"Deduplication: {len(unique_items)} unique, {len(duplicates)} duplicates"
        )
        return unique_items, duplicates
