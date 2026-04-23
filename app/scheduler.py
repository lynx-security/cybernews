"""APScheduler-based job scheduling for daily runs."""

import asyncio
from datetime import UTC, datetime

from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from app.config import settings
from app.db import init_db, session_scope, StoryRepository
from sqlalchemy import delete, select
from app.filters.dedupe import Deduplicator
from app.filters.relevance import RelevanceFilter
from app.filters.trends import TrendingAnalyzer
from app.models import CVEMention, DailyRanking, Story, StoryStatus
from app.sources.config import load_sources_config
from app.sources.crawler import NewsCrawler
from app.outputs.site_output import SiteOutput
from app.summarizer import Summarizer
from app.utils.logging import get_logger

logger = get_logger(__name__)


class NewsAggregatorJob:
    """Main job for aggregating and processing news."""

    def __init__(self):
        self.config = load_sources_config()
        self.crawler = NewsCrawler(self.config)
        self.filter = RelevanceFilter(self.config)
        self.deduplicator = Deduplicator()
        self.summarizer = Summarizer()
        self.trending = TrendingAnalyzer()

    async def run(self) -> None:
        """Execute the full aggregation pipeline."""
        log_id = None

        async with session_scope() as session:
            repo = StoryRepository(session)

            try:
                # Create processing log
                log = await repo.create_processing_log()
                log_id = log.id

                logger.info("=" * 60)
                logger.info("Starting daily offensive security news aggregation")
                logger.info("=" * 60)

                # Step 1: Crawl all sources
                logger.info("Phase 1: Crawling sources...")
                articles = await self.crawler.crawl_all_sources()

                await repo.update_processing_log(
                    log_id,
                    stories_fetched=len(articles),
                )

                # Step 2: Enrich top articles with full content
                logger.info("Phase 2: Enriching articles...")
                articles = await self.crawler.enrich_articles(articles)

                # Step 3: Filter and score by relevance
                logger.info("Phase 3: Filtering and scoring...")
                scored_items = self.filter.filter_articles(articles)

                await repo.update_processing_log(
                    log_id,
                    stories_filtered=len(scored_items),
                )

                # Step 4: Deduplicate
                if settings.enable_deduplication:
                    logger.info("Phase 4: Deduplicating...")
                    unique_items, duplicates = await self.deduplicator.deduplicate_batch(
                        scored_items, repo
                    )
                    # Mark duplicates
                    for item, original_id in duplicates:
                        logger.debug(f"Duplicate found: {item.article.title[:50]}")
                else:
                    unique_items = scored_items

                # Step 5: Process and save unique items
                logger.info(f"Phase 5: Processing {len(unique_items)} unique stories...")
                processed_count = 0

                for scored in unique_items:
                    try:
                        # Create story
                        story = Story(
                            url=scored.article.url,
                            title=scored.article.title,
                            summary=scored.article.summary,
                            content=scored.article.content,
                            source_name=scored.article.source_name,
                            source_category=scored.article.source_category,
                            published_date=scored.article.published_date,
                            relevance_score=scored.relevance_score,
                            risk_level=scored.risk_level,
                            status=StoryStatus.PROCESSED,
                            matched_keywords=scored.matched_keywords,
                            tags=scored.tags,
                            content_hash=scored.article.content_hash,
                            why_matters=scored.why_matters,
                        )

                        # AI summarization (if enabled)
                        if settings.enable_ai_summary and scored.article.content:
                            try:
                                ai_result = await self.summarizer.summarize(
                                    scored.article.title,
                                    scored.article.content,
                                    scored.matched_keywords,
                                )
                                if ai_result:
                                    story.ai_summary = ai_result.summary
                                    if ai_result.tactical_relevance:
                                        story.why_matters = ai_result.tactical_relevance
                            except Exception as e:
                                logger.warning(f"AI summarization failed: {e}")

                        story = await repo.create_story(story)
                        processed_count += 1

                        # Extract and record CVEs (deduplicated)
                        cves = self.trending.extract_cves_from_text(
                            f"{story.title} {story.summary or ''}"
                        )
                        seen_cves = set()
                        for cve in cves:
                            cve_upper = cve.upper()
                            if cve_upper in seen_cves:
                                continue
                            seen_cves.add(cve_upper)
                            # Check if already exists
                            existing = await session.execute(
                                select(CVEMention).where(
                                    CVEMention.story_id == story.id,
                                    CVEMention.cve_id == cve_upper,
                                )
                            )
                            if existing.scalar_one_or_none() is None:
                                cve_mention = CVEMention(
                                    story_id=story.id,
                                    cve_id=cve_upper,
                                )
                                session.add(cve_mention)

                    except Exception as e:
                        logger.error(f"Error processing story: {e}")
                        continue

                await repo.update_processing_log(
                    log_id,
                    stories_processed=processed_count,
                    status="completed",
                    completed_at=datetime.now(UTC),
                )

                # Step 6: Update daily rankings
                logger.info("Phase 6: Updating daily rankings...")
                await self._update_daily_rankings(repo)

                # Step 7: Generate outputs
                logger.info("Phase 7: Generating outputs...")
                await self._generate_outputs(repo)

                logger.info("=" * 60)
                logger.info(f"Aggregation complete: {processed_count} stories processed")
                logger.info("=" * 60)

            except Exception as e:
                logger.error(f"Aggregation job failed: {e}")
                if log_id:
                    await repo.update_processing_log(
                        log_id,
                        status="error",
                        completed_at=datetime.now(UTC),
                        errors=[str(e)],
                    )
                raise

    async def _update_daily_rankings(self, repo: StoryRepository) -> None:
        """Update daily rankings for top stories."""
        today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)

        # Re-running the same day should refresh rankings, not crash on UNIQUE(date, rank).
        await repo.session.execute(delete(DailyRanking).where(DailyRanking.date == today))

        # Get top stories
        top_stories = await repo.get_top_stories(
            limit=settings.max_stories_per_day,
            min_score=25,
        )

        for rank, story in enumerate(top_stories, start=1):
            daily_rank = DailyRanking(
                story_id=story.id,
                date=today,
                rank=rank,
                included_in_digest=True,
            )
            repo.session.add(daily_rank)

    async def _generate_outputs(self, repo: StoryRepository) -> None:
        """Generate all output formats."""
        from app.outputs.cli import CLIReporter
        from app.outputs.json_output import JSONOutput

        # Get top stories
        top_stories = await repo.get_top_stories(
            limit=settings.max_stories_per_day,
            min_score=25,
        )

        # Get immediate attention items directly from ranked stories.
        immediate_attention = [
            story for story in top_stories if story.risk_level.value in {"critical", "high"}
        ][:10]

        # Get trending stats
        stats = await self.trending.generate_daily_stats(repo)
        trending_topics = await self.trending.get_trending_topics(repo, days=30)
        recurring_cves = await self.trending.get_recurring_cves(repo, days=30)
        exploitable = await self.trending.get_exploitable_vulnerabilities(repo, days=7)

        # Generate outputs
        cli_reporter = CLIReporter()
        cli_reporter.generate_report(
            top_stories,
            immediate_attention,
            trending_topics,
            recurring_cves,
            exploitable,
            stats,
        )

        json_output = JSONOutput()
        await json_output.save(
            top_stories,
            immediate_attention,
            trending_topics,
            recurring_cves,
            exploitable,
            stats,
        )
        site_output = SiteOutput()
        site_output.build()

        logger.info(f"Outputs saved to {settings.output_dir}")


def create_scheduler() -> AsyncIOScheduler:
    """Create and configure the scheduler."""
    scheduler = AsyncIOScheduler()

    # Parse run time
    hour, minute = map(int, settings.scheduler_run_time.split(":"))

    # Add daily job
    scheduler.add_job(
        run_aggregation_job,
        trigger=CronTrigger(hour=hour, minute=minute),
        id="daily_aggregation",
        name="Daily Offensive Security News Aggregation",
        replace_existing=True,
    )

    # Add job listeners
    scheduler.add_listener(on_job_executed, EVENT_JOB_EXECUTED)
    scheduler.add_listener(on_job_error, EVENT_JOB_ERROR)

    return scheduler


async def run_aggregation_job() -> None:
    """Wrapper to run the aggregation job."""
    job = NewsAggregatorJob()
    await job.run()


def on_job_executed(event) -> None:
    """Handle successful job execution."""
    logger.info(f"Job {event.job_id} executed successfully")


def on_job_error(event) -> None:
    """Handle job execution error."""
    logger.error(f"Job {event.job_id} failed: {event.exception}")


async def run_once() -> None:
    """Run aggregation once (for manual execution)."""
    await init_db()
    job = NewsAggregatorJob()
    await job.run()
