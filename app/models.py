"""SQLAlchemy database models for the intelligence aggregator."""

import uuid
from datetime import datetime, timedelta
from enum import Enum as PyEnum
from typing import List, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Base class for all database models."""

    pass


class RiskLevel(PyEnum):
    """Risk level classification for offensive relevance."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class StoryStatus(PyEnum):
    """Processing status for stories."""

    PENDING = "pending"
    PROCESSED = "processed"
    FILTERED = "filtered"
    ERROR = "error"
    DUPLICATE = "duplicate"


class Story(Base):
    """News story/article from a source."""

    __tablename__ = "stories"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    url: Mapped[str] = mapped_column(String(2048), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(1024), nullable=False)
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    source_category: Mapped[str] = mapped_column(String(100), nullable=False)
    published_date: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime, default=func.now(), nullable=False
    )

    # Relevance scoring
    relevance_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    risk_level: Mapped[RiskLevel] = mapped_column(
        Enum(RiskLevel), default=RiskLevel.LOW, nullable=False
    )
    status: Mapped[StoryStatus] = mapped_column(
        Enum(StoryStatus), default=StoryStatus.PENDING, nullable=False
    )

    # Content analysis
    matched_keywords: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    tags: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)

    # Dedupe tracking
    content_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    duplicate_of_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("stories.id"), nullable=True
    )

    # Summarization
    ai_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    why_matters: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Relationships
    duplicates: Mapped[List["Story"]] = relationship(
        "Story",
        back_populates="parent",
        remote_side=[id],
        foreign_keys=[duplicate_of_id],
    )
    parent: Mapped[Optional["Story"]] = relationship(
        "Story",
        back_populates="duplicates",
        foreign_keys=[duplicate_of_id],
    )
    cve_mentions: Mapped[List["CVEMention"]] = relationship(
        back_populates="story", cascade="all, delete-orphan"
    )
    daily_rankings: Mapped[List["DailyRanking"]] = relationship(
        back_populates="story", cascade="all, delete-orphan"
    )

    __table_args__ = (UniqueConstraint("url", "content_hash", name="uq_story_url_hash"),)

    def __repr__(self) -> str:
        return f"<Story(id={self.id[:8]}, title={self.title[:50]}, score={self.relevance_score})>"


class CVEMention(Base):
    """Track CVE mentions across stories."""

    __tablename__ = "cve_mentions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    story_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("stories.id"), nullable=False, index=True
    )
    cve_id: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    first_seen: Mapped[datetime] = mapped_column(
        DateTime, default=func.now(), nullable=False
    )
    mention_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    story: Mapped["Story"] = relationship(back_populates="cve_mentions")

    __table_args__ = (UniqueConstraint("story_id", "cve_id", name="uq_cve_story"),)


class DailyRanking(Base):
    """Daily ranking of top stories."""

    __tablename__ = "daily_rankings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    story_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("stories.id"), nullable=False, index=True
    )
    date: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    rank: Mapped[int] = mapped_column(Integer, nullable=False)
    included_in_digest: Mapped[bool] = mapped_column(Boolean, default=False)

    story: Mapped["Story"] = relationship(back_populates="daily_rankings")

    __table_args__ = (UniqueConstraint("date", "rank", name="uq_daily_rank"),)


class TrendingTopic(Base):
    """Track trending topics over time."""

    __tablename__ = "trending_topics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    topic: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    date: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    mention_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    related_stories: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)

    __table_args__ = (UniqueConstraint("topic", "date", name="uq_topic_date"),)


class ProcessingLog(Base):
    """Log of processing runs."""

    __tablename__ = "processing_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    stories_fetched: Mapped[int] = mapped_column(Integer, default=0)
    stories_filtered: Mapped[int] = mapped_column(Integer, default=0)
    stories_processed: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[Optional[List[str]]] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="running")
