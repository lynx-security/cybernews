"""Article parsing and content extraction."""

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from urllib.parse import urljoin, urlparse

import feedparser
import httpx
import trafilatura
from bs4 import BeautifulSoup

from app.config import settings
from app.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class Article:
    """Represents a parsed news article."""

    title: str
    url: str
    source_name: str
    source_category: str
    published_date: Optional[datetime] = None
    summary: Optional[str] = None
    content: Optional[str] = None
    author: Optional[str] = None
    tags: list[str] = field(default_factory=list)
    content_hash: Optional[str] = None

    def __post_init__(self):
        if self.content and not self.content_hash:
            self.content_hash = self._compute_hash()

    def _compute_hash(self) -> str:
        """Compute hash of normalized content for deduplication."""
        if not self.content:
            return ""
        # Normalize: lowercase, remove extra whitespace
        normalized = re.sub(r'\s+', ' ', self.content.lower().strip())
        return hashlib.sha256(normalized.encode()).hexdigest()[:32]


class ArticleParser:
    """Parse articles from various sources."""

    def __init__(self, user_agents: Optional[list[str]] = None):
        self.user_agents = user_agents or settings.user_agents
        self.current_ua_index = 0

    def get_user_agent(self) -> str:
        """Get next user agent in rotation."""
        if not self.user_agents:
            return "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        ua = self.user_agents[self.current_ua_index % len(self.user_agents)]
        self.current_ua_index += 1
        return ua

    async def fetch_with_retry(
        self,
        url: str,
        max_retries: int = 3,
        timeout: float = 30.0,
    ) -> Optional[str]:
        """Fetch URL with retry logic and rotating user agents."""
        headers = {
            "User-Agent": self.get_user_agent(),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive",
        }

        for attempt in range(max_retries):
            try:
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(timeout),
                    follow_redirects=True,
                    http2=True,
                ) as client:
                    response = await client.get(url, headers=headers)
                    response.raise_for_status()
                    return response.text
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 403:
                    logger.warning(f"Access denied for {url}, may need different approach")
                    return None
                logger.warning(f"HTTP error {e.response.status_code} for {url}, attempt {attempt + 1}")
            except Exception as e:
                logger.warning(f"Error fetching {url}, attempt {attempt + 1}: {e}")

            # Exponential backoff
            import asyncio
            await asyncio.sleep(2 ** attempt)

        return None

    def parse_rss_feed(
        self,
        feed_content: str,
        source_name: str,
        source_category: str,
        base_url: str,
    ) -> list[Article]:
        """Parse RSS feed content."""
        articles = []
        feed = feedparser.parse(feed_content)

        for entry in feed.entries:
            try:
                # Extract title
                title = entry.get("title", "")
                if not title:
                    continue

                # Extract URL
                link = entry.get("link", "")
                if not link:
                    continue
                # Ensure absolute URL
                if not link.startswith("http"):
                    link = urljoin(base_url, link)

                # Extract published date
                published = None
                if "published_parsed" in entry:
                    import time
                    published = datetime.fromtimestamp(time.mktime(entry.published_parsed))
                elif "updated_parsed" in entry:
                    import time
                    published = datetime.fromtimestamp(time.mktime(entry.updated_parsed))

                # Extract summary/description
                summary = entry.get("summary", "")
                if not summary and "description" in entry:
                    summary = entry.description

                # Clean up HTML in summary
                if summary:
                    soup = BeautifulSoup(summary, "html.parser")
                    summary = soup.get_text(separator=" ", strip=True)[:500]

                # Extract tags/categories
                tags = []
                if "tags" in entry:
                    tags = [tag.term for tag in entry.tags if hasattr(tag, "term")]
                elif "categories" in entry:
                    tags = entry.categories

                article = Article(
                    title=title.strip(),
                    url=link,
                    source_name=source_name,
                    source_category=source_category,
                    published_date=published,
                    summary=summary,
                    author=entry.get("author"),
                    tags=tags,
                )
                articles.append(article)

            except Exception as e:
                logger.error(f"Error parsing RSS entry: {e}")
                continue

        return articles

    def parse_html_feed(
        self,
        html_content: str,
        source_name: str,
        source_category: str,
        base_url: str,
        selectors: dict,
    ) -> list[Article]:
        """Parse HTML page using CSS selectors."""
        articles = []
        soup = BeautifulSoup(html_content, "html.parser")

        article_selector = selectors.get("article", "article")
        title_selector = selectors.get("title", "h2 a, .post-title")
        link_selector = selectors.get("link", "a[href]")
        date_selector = selectors.get("date", "time, .post-date")
        summary_selector = selectors.get("summary", ".post-excerpt, .entry-summary")

        article_elements = soup.select(article_selector)

        for element in article_elements:
            try:
                # Extract title
                title_elem = element.select_one(title_selector)
                if not title_elem:
                    continue
                title = title_elem.get_text(strip=True)

                # Extract link
                link_elem = element.select_one(link_selector)
                if not link_elem:
                    continue
                link = link_elem.get("href", "")
                if not link:
                    continue
                if not link.startswith("http"):
                    link = urljoin(base_url, link)

                # Extract date
                published = None
                date_elem = element.select_one(date_selector)
                if date_elem:
                    date_str = date_elem.get("datetime") or date_elem.get_text(strip=True)
                    published = self._parse_date(date_str)

                # Extract summary
                summary = ""
                summary_elem = element.select_one(summary_selector)
                if summary_elem:
                    summary = summary_elem.get_text(separator=" ", strip=True)[:500]

                article = Article(
                    title=title,
                    url=link,
                    source_name=source_name,
                    source_category=source_category,
                    published_date=published,
                    summary=summary,
                )
                articles.append(article)

            except Exception as e:
                logger.error(f"Error parsing HTML entry: {e}")
                continue

        return articles

    async def extract_full_content(self, url: str) -> Optional[str]:
        """Extract full article content using trafilatura."""
        try:
            html = await self.fetch_with_retry(url, max_retries=2)
            if not html:
                return None

            # Use trafilatura for content extraction
            content = trafilatura.extract(
                html,
                include_comments=False,
                include_tables=False,
                deduplicate=True,
                target_language="en",
            )
            return content
        except Exception as e:
            logger.warning(f"Failed to extract content from {url}: {e}")
            return None

    def _parse_date(self, date_str: str) -> Optional[datetime]:
        """Parse various date formats."""
        if not date_str:
            return None

        from dateutil import parser as date_parser

        try:
            return date_parser.parse(date_str)
        except Exception:
            pass

        # Try common formats
        formats = [
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%d",
            "%B %d, %Y",
            "%b %d, %Y",
            "%d %B %Y",
            "%d %b %Y",
            "%m/%d/%Y",
            "%d/%m/%Y",
        ]

        for fmt in formats:
            try:
                return datetime.strptime(date_str.strip(), fmt)
            except ValueError:
                continue

        return None
