"""Async news crawler with rate limiting and retry logic."""

import asyncio
import random
from datetime import datetime
from typing import Optional

from app.config import settings
from app.sources.config import SourceConfig, SourcesConfig
from app.sources.parser import Article, ArticleParser
from app.utils.logging import get_logger

logger = get_logger(__name__)


class RateLimiter:
    """Simple rate limiter for requests."""

    def __init__(self, requests_per_minute: int = 30):
        self.requests_per_minute = requests_per_minute
        self.min_interval = 60.0 / requests_per_minute
        self.last_request_time: dict[str, float] = {}
        self.lock = asyncio.Lock()

    async def acquire(self, domain: str):
        """Acquire permission to make a request."""
        async with self.lock:
            now = asyncio.get_event_loop().time()
            last_time = self.last_request_time.get(domain, 0)
            elapsed = now - last_time

            if elapsed < self.min_interval:
                delay = self.min_interval - elapsed
                await asyncio.sleep(delay)

            self.last_request_time[domain] = asyncio.get_event_loop().time()


class NewsCrawler:
    """Crawler for fetching news from multiple sources."""

    def __init__(self, config: SourcesConfig):
        self.config = config
        self.parser = ArticleParser()
        self.rate_limiter = RateLimiter(settings.rate_limit_per_minute)
        self.semaphore = asyncio.Semaphore(settings.concurrent_requests)

    async def crawl_source(self, source: SourceConfig) -> list[Article]:
        """Crawl a single source and return articles."""
        articles: list[Article] = []
        url = source.rss_url or source.url

        # Get domain for rate limiting
        from urllib.parse import urlparse
        domain = urlparse(url).netloc

        try:
            await self.rate_limiter.acquire(domain)

            # Add random delay to be polite
            await asyncio.sleep(random.uniform(0.5, settings.delay_between_requests))

            logger.info(f"Fetching {source.name} from {url}")

            content = await self.parser.fetch_with_retry(
                url,
                max_retries=settings.max_retries,
                timeout=settings.request_timeout,
            )

            if not content:
                logger.warning(f"Failed to fetch {source.name}")
                return articles

            if source.type == "rss" or (source.rss_url and url == source.rss_url):
                articles = self.parser.parse_rss_feed(
                    content,
                    source.name,
                    source.category,
                    source.url,
                )
            elif source.type == "html":
                if source.selectors:
                    articles = self.parser.parse_html_feed(
                        content,
                        source.name,
                        source.category,
                        source.url,
                        source.selectors,
                    )
                else:
                    logger.warning(f"No selectors configured for HTML source: {source.name}")

            logger.info(f"Parsed {len(articles)} articles from {source.name}")

        except Exception as e:
            logger.error(f"Error crawling {source.name}: {e}")

        return articles

    async def crawl_all_sources(self) -> list[Article]:
        """Crawl all configured sources concurrently."""
        all_articles: list[Article] = []

        # Sort by priority (highest first)
        sorted_sources = sorted(
            self.config.sources,
            key=lambda s: s.priority,
            reverse=True,
        )

        # Create tasks for concurrent crawling
        tasks = [
            self._crawl_with_semaphore(source)
            for source in sorted_sources
        ]

        results = await asyncio.gather(*tasks, return_exceptions=True)

        for source, result in zip(sorted_sources, results):
            if isinstance(result, Exception):
                logger.error(f"Failed to crawl {source.name}: {result}")
                continue
            all_articles.extend(result)

        logger.info(f"Total articles fetched: {len(all_articles)}")
        return all_articles

    async def _crawl_with_semaphore(self, source: SourceConfig) -> list[Article]:
        """Crawl source with concurrency control."""
        async with self.semaphore:
            return await self.crawl_source(source)

    async def enrich_articles(self, articles: list[Article]) -> list[Article]:
        """Fetch full content for top-priority articles."""
        # Only enrich high-priority articles to save bandwidth
        enrich_limit = 20
        to_enrich = articles[:enrich_limit]

        enrichment_tasks = [
            self._enrich_single(article)
            for article in to_enrich
        ]

        enriched = await asyncio.gather(*enrichment_tasks, return_exceptions=True)

        for i, result in enumerate(enriched):
            if isinstance(result, Exception):
                logger.warning(f"Failed to enrich article {to_enrich[i].url}: {result}")
            elif result:
                to_enrich[i].content = result
                to_enrich[i].content_hash = to_enrich[i]._compute_hash()

        return articles

    async def _enrich_single(self, article: Article) -> Optional[str]:
        """Fetch full content for a single article."""
        from urllib.parse import urlparse

        domain = urlparse(article.url).netloc
        await self.rate_limiter.acquire(domain)

        return await self.parser.extract_full_content(article.url)
