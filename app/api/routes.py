"""FastAPI route handlers."""

from datetime import UTC, datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.db import StoryRepository, get_session
from app.filters.trends import TrendingAnalyzer
from app.models import RiskLevel, Story, StoryStatus

router = APIRouter()


# Pydantic models for API responses
from pydantic import BaseModel


class StoryResponse(BaseModel):
    id: str
    title: str
    url: str
    source_name: str
    source_category: str
    published_date: Optional[str]
    summary: Optional[str]
    ai_summary: Optional[str]
    why_matters: Optional[str]
    relevance_score: float
    risk_level: str
    tags: Optional[list]
    matched_keywords: Optional[dict]

    class Config:
        from_attributes = True


class DailyDigestResponse(BaseModel):
    date: str
    generated_at: str
    total_stories: int
    stories: list[StoryResponse]
    trending_topics: list[dict]
    exploitable_count: int


class TrendingResponse(BaseModel):
    period_days: int
    trending_topics: list[dict]
    recurring_cves: list[dict]
    exploitable_vulnerabilities: list[dict]


@router.get("/")
async def root():
    """Root endpoint with API info."""
    return {
        "name": "Offensive Security Intelligence Aggregator",
        "version": "1.0.0",
        "endpoints": {
            "daily": "/daily - Get today's top stories",
            "stories": "/stories - Browse all stories",
            "trending": "/trending - Get trending topics",
            "dashboard": "/dashboard - HTML dashboard",
            "health": "/health - Health check",
        },
    }


@router.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "healthy", "timestamp": datetime.now(UTC).isoformat()}


@router.get("/daily", response_model=DailyDigestResponse)
async def get_daily_digest(
    limit: int = Query(default=10, ge=1, le=50),
    min_score: float = Query(default=25.0, ge=0),
    session: AsyncSession = Depends(get_session),
):
    """Get today's daily digest of top offensive security stories."""
    repo = StoryRepository(session)

    # Get today's date
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)

    # Get top stories
    stories = await repo.get_top_stories(limit=limit, min_score=min_score)

    # Get trending data
    analyzer = TrendingAnalyzer()
    trending = await analyzer.get_trending_topics(repo, days=7, top_n=10)
    exploitable = await analyzer.get_exploitable_vulnerabilities(repo, days=7)

    return DailyDigestResponse(
        date=today.strftime("%Y-%m-%d"),
        generated_at=datetime.now(UTC).isoformat(),
        total_stories=len(stories),
        stories=[
            StoryResponse(
                id=s.id,
                title=s.title,
                url=s.url,
                source_name=s.source_name,
                source_category=s.source_category,
                published_date=s.published_date.isoformat() if s.published_date else None,
                summary=s.summary,
                ai_summary=s.ai_summary,
                why_matters=s.why_matters,
                relevance_score=s.relevance_score,
                risk_level=s.risk_level.value,
                tags=s.tags,
                matched_keywords=s.matched_keywords,
            )
            for s in stories
        ],
        trending_topics=[{"topic": t, "mentions": c} for t, c in trending],
        exploitable_count=len(exploitable),
    )


@router.get("/stories", response_model=list[StoryResponse])
async def get_stories(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    min_score: float = Query(default=0.0, ge=0),
    risk_level: Optional[str] = None,
    source: Optional[str] = None,
    tag: Optional[str] = None,
    session: AsyncSession = Depends(get_session),
):
    """Browse stories with filtering options."""
    repo = StoryRepository(session)

    # Build query
    query = select(Story).where(Story.relevance_score >= min_score)

    if risk_level:
        try:
            level = RiskLevel(risk_level.lower())
            query = query.where(Story.risk_level == level)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid risk level: {risk_level}")

    if source:
        query = query.where(Story.source_name.ilike(f"%{source}%"))

    query = (
        query.where(Story.status == StoryStatus.PROCESSED)
        .order_by(desc(Story.relevance_score))
        .offset(offset)
        .limit(limit)
    )

    result = await session.execute(query)
    stories = result.scalars().all()

    # Filter by tag if specified
    if tag:
        stories = [s for s in stories if s.tags and tag in s.tags]

    return [
        StoryResponse(
            id=s.id,
            title=s.title,
            url=s.url,
            source_name=s.source_name,
            source_category=s.source_category,
            published_date=s.published_date.isoformat() if s.published_date else None,
            summary=s.summary,
            ai_summary=s.ai_summary,
            why_matters=s.why_matters,
            relevance_score=s.relevance_score,
            risk_level=s.risk_level.value,
            tags=s.tags,
            matched_keywords=s.matched_keywords,
        )
        for s in stories
    ]


@router.get("/stories/{story_id}", response_model=StoryResponse)
async def get_story(
    story_id: str,
    session: AsyncSession = Depends(get_session),
):
    """Get a specific story by ID."""
    story = await session.get(Story, story_id)
    if not story:
        raise HTTPException(status_code=404, detail="Story not found")

    return StoryResponse(
        id=story.id,
        title=story.title,
        url=story.url,
        source_name=story.source_name,
        source_category=story.source_category,
        published_date=story.published_date.isoformat() if story.published_date else None,
        summary=story.summary,
        ai_summary=story.ai_summary,
        why_matters=story.why_matters,
        relevance_score=story.relevance_score,
        risk_level=story.risk_level.value,
        tags=story.tags,
        matched_keywords=story.matched_keywords,
    )


@router.get("/trending", response_model=TrendingResponse)
async def get_trending(
    days: int = Query(default=30, ge=1, le=90),
    session: AsyncSession = Depends(get_session),
):
    """Get trending topics and recurring CVEs."""
    repo = StoryRepository(session)
    analyzer = TrendingAnalyzer()

    trending = await analyzer.get_trending_topics(repo, days=days, top_n=20)
    cves = await analyzer.get_recurring_cves(repo, days=days)
    exploitable = await analyzer.get_exploitable_vulnerabilities(repo, days=days)

    return TrendingResponse(
        period_days=days,
        trending_topics=[{"topic": t, "mentions": c} for t, c in trending],
        recurring_cves=[{"cve": c, "mentions": m} for c, m in cves],
        exploitable_vulnerabilities=exploitable[:20],
    )


@router.get("/dashboard", response_class=HTMLResponse)
async def get_dashboard(session: AsyncSession = Depends(get_session)):
    """Render HTML dashboard."""
    if not settings.enable_html_dashboard:
        return HTMLResponse("HTML dashboard is disabled")

    repo = StoryRepository(session)
    analyzer = TrendingAnalyzer()

    # Get data
    stories = await repo.get_top_stories(limit=20, min_score=25)
    trending = await analyzer.get_trending_topics(repo, days=30, top_n=15)
    exploitable = await analyzer.get_exploitable_vulnerabilities(repo, days=14)
    cves = await analyzer.get_recurring_cves(repo, days=30)

    # Get immediate attention items
    immediate = [s for s in stories if s.risk_level in (RiskLevel.CRITICAL, RiskLevel.HIGH)]

    # Get stats
    stats = await analyzer.generate_daily_stats(repo)

    # Build simple HTML response
    html = f"""<!DOCTYPE html>
<html>
<head><title>OffIntel Dashboard</title><style>
body {{ font-family: monospace; background: #0a0a0f; color: #e0e0e0; padding: 20px; }}
h1 {{ color: #ff4444; }} .critical {{ color: #ff4444; }} .high {{ color: #ff8800; }}
.story {{ border: 1px solid #2a2a3a; padding: 10px; margin: 10px 0; border-radius: 5px; }}
.meta {{ color: #9090a0; font-size: 0.9em; }}
a {{ color: #00ddff; text-decoration: none; }}
.stats {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin: 20px 0; }}
.stat-box {{ background: #1a1a24; padding: 15px; text-align: center; border-radius: 5px; }}
</style></head>
<body>
<h1>🔴 OFFINTEL - Offensive Security Intelligence</h1>
<p>Generated: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}</p>
<div class="stats">
    <div class="stat-box"><h2>{stats.get('total_stories', 0)}</h2><p>Stories</p></div>
    <div class="stat-box"><h2>{len([s for s in stories if s.risk_level.value == 'critical'])}</h2><p class="critical">Critical</p></div>
    <div class="stat-box"><h2>{len(exploitable)}</h2><p>Exploitable</p></div>
    <div class="stat-box"><h2>{len(cves)}</h2><p>Recurring CVEs</p></div>
</div>
<h2>Top Stories</h2>
"""
    for story in stories[:10]:
        risk_class = story.risk_level.value
        tags = ', '.join(story.tags[:3]) if story.tags else 'N/A'
        html += f"""
<div class="story">
    <a href="{story.url}" target="_blank"><strong>{story.title[:80]}{'...' if len(story.title) > 80 else ''}</strong></a>
    <div class="meta">
        <span class="{risk_class}">{story.risk_level.value.upper()}</span> | 
        Score: {story.relevance_score:.1f} | 
        Source: {story.source_name} | 
        Tags: {tags}
    </div>
    <div>{story.why_matters or ''}</div>
</div>
"""
    html += "<h2>API Endpoints</h2><ul>"
    html += '<li><a href="/daily">/daily</a> - Daily digest</li>'
    html += '<li><a href="/stories">/stories</a> - All stories</li>'
    html += '<li><a href="/trending">/trending</a> - Trending topics</li>'
    html += '</ul></body></html>'

    return HTMLResponse(content=html)


@router.post("/trigger")
async def trigger_aggregation():
    """Manually trigger aggregation job."""
    from app.scheduler import run_aggregation_job

    try:
        await run_aggregation_job()
        return {"status": "success", "message": "Aggregation completed"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Aggregation failed: {str(e)}")
