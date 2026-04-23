"""Main entry point for the Offensive Security Intelligence Aggregator."""

import asyncio
import sys
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI

from app.api.routes import router
from app.config import settings
from app.db import init_db
from app.scheduler import create_scheduler, run_once
from app.utils.logging import get_logger, setup_logging

logger = get_logger(__name__)


def create_app() -> FastAPI:
    """Create and configure FastAPI application."""
    setup_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        """Application lifespan handler."""
        # Startup
        logger.info("Initializing database...")
        await init_db()
        logger.info("Database initialized")
        yield
        # Shutdown
        logger.info("Shutting down...")

    app = FastAPI(
        title="Offensive Security Intelligence Aggregator",
        description="Daily offensive security news aggregation for pentesters and red teamers",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.include_router(router, prefix="")

    return app


app = create_app()


def run_api():
    """Run the FastAPI server."""
    uvicorn.run(
        "app.main:app",
        host=settings.api_host,
        port=settings.api_port,
        workers=settings.api_workers,
        reload=False,
    )


def run_scheduler():
    """Run the scheduler for daily aggregation."""
    setup_logging()
    asyncio.run(_run_scheduler())


async def _run_scheduler():
    """Async scheduler runner."""
    await init_db()

    scheduler = create_scheduler()
    scheduler.start()

    logger.info(f"Scheduler started. Daily run at {settings.scheduler_run_time} {settings.scheduler_timezone}")

    # Keep the scheduler running
    try:
        while True:
            await asyncio.sleep(3600)  # Sleep for an hour
    except (KeyboardInterrupt, SystemExit):
        logger.info("Shutting down scheduler...")
        scheduler.shutdown()


async def run_single():
    """Run aggregation once."""
    setup_logging()
    await run_once()


def main():
    """Main CLI entry point."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Offensive Security Intelligence Aggregator",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python -m app.main api              # Run API server
  python -m app.main scheduler        # Run daily scheduler
  python -m app.main run-once         # Run aggregation once
  python -m app.main init             # Initialize database only
        """,
    )

    parser.add_argument(
        "command",
        choices=["api", "scheduler", "run-once", "init"],
        help="Command to execute",
    )

    args = parser.parse_args()

    if args.command == "api":
        run_api()
    elif args.command == "scheduler":
        run_scheduler()
    elif args.command == "run-once":
        asyncio.run(run_single())
    elif args.command == "init":
        asyncio.run(init_db())
        print("Database initialized successfully")
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == "__main__":
    main()
