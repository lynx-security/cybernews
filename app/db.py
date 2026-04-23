"""Database connection and session management."""

from contextlib import asynccontextmanager
from typing import AsyncGenerator, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.config import settings
from app.models import (
    Base,
    CVEMention,
    DailyRanking,
    ProcessingLog,
    RiskLevel,
    Story,
    StoryStatus,
    TrendingTopic,
)

# Convert SQLite URL to async format
def get_async_db_url():
    """Convert sync SQLite URL to async aiosqlite URL."""
    url = settings.database_url
    if url.startswith("sqlite:///"):
        return url.replace("sqlite:///", "sqlite+aiosqlite:///")
    return url

# Create async engine
engine = create_async_engine(
    get_async_db_url(),
    poolclass=NullPool,
    echo=False,
)

# Session factory
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def init_db() -> None:
    """Initialize database tables."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """Get database session."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


@asynccontextmanager
async def session_scope() -> AsyncGenerator[AsyncSession, None]:
    """Context manager for database sessions."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


class StoryRepository:
    """Repository for story database operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_story(self, story: Story) -> Story:
        """Create a new story."""
        self.session.add(story)
        await self.session.flush()
        await self.session.refresh(story)
        return story

    async def get_story_by_url(self, url: str) -> Optional[Story]:
        """Get story by URL."""
        result = await self.session.execute(
            select(Story).where(Story.url == url)
        )
        return result.scalar_one_or_none()

    async def get_story_by_hash(self, content_hash: str) -> Optional[Story]:
        """Get story by content hash (for deduplication)."""
        if not content_hash:
            return None
        result = await self.session.execute(
            select(Story).where(Story.content_hash == content_hash)
        )
        return result.scalar_one_or_none()

    async def get_top_stories(
        self,
        limit: int = 10,
        min_score: float = 0.0,
        status: Optional[StoryStatus] = None,
    ) -> list[Story]:
        """Get top stories by relevance score."""
        query = select(Story).where(Story.relevance_score >= min_score)

        if status:
            query = query.where(Story.status == status)
        else:
            query = query.where(Story.status == StoryStatus.PROCESSED)

        query = query.order_by(Story.relevance_score.desc()).limit(limit)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def get_stories_by_date(
        self,
        date,
        limit: int = 50,
    ) -> list[Story]:
        """Get stories from a specific date."""
        from datetime import timedelta

        next_day = date + timedelta(days=1)
        result = await self.session.execute(
            select(Story)
            .where(Story.fetched_at >= date)
            .where(Story.fetched_at < next_day)
            .where(Story.status == StoryStatus.PROCESSED)
            .order_by(Story.relevance_score.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def update_story(self, story: Story) -> Story:
        """Update an existing story."""
        await self.session.merge(story)
        await self.session.flush()
        await self.session.refresh(story)
        return story

    async def mark_duplicate(
        self, story_id: str, duplicate_of_id: str
    ) -> None:
        """Mark a story as duplicate of another."""
        story = await self.session.get(Story, story_id)
        if story:
            story.duplicate_of_id = duplicate_of_id
            story.status = StoryStatus.DUPLICATE
            await self.session.flush()

    async def get_cve_mentions(self, days: int = 30) -> list[CVEMention]:
        """Get CVE mentions from the last N days."""
        from datetime import datetime, timedelta

        cutoff = datetime.utcnow() - timedelta(days=days)
        result = await self.session.execute(
            select(CVEMention)
            .where(CVEMention.first_seen >= cutoff)
            .order_by(CVEMention.mention_count.desc())
        )
        return list(result.scalars().all())

    async def create_processing_log(self) -> ProcessingLog:
        """Create a new processing log entry."""
        log = ProcessingLog()
        self.session.add(log)
        await self.session.flush()
        await self.session.refresh(log)
        return log

    async def update_processing_log(
        self, log_id: int, **kwargs
    ) -> None:
        """Update processing log."""
        log = await self.session.get(ProcessingLog, log_id)
        if log:
            for key, value in kwargs.items():
                setattr(log, key, value)
            await self.session.flush()


async def cleanup_old_stories(days: int = 30) -> int:
    """Remove stories older than N days."""
    from datetime import datetime, timedelta

    async with session_scope() as session:
        cutoff = datetime.utcnow() - timedelta(days=days)
        result = await session.execute(
            select(Story).where(Story.fetched_at < cutoff)
        )
        old_stories = result.scalars().all()
        count = len(old_stories)
        for story in old_stories:
            await session.delete(story)
        await session.flush()
        return count
