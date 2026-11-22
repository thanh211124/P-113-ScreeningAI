"""Run with python -m src.workers.interview_worker after applying migrations."""

import asyncio
import argparse
import logging
import uuid

from sqlalchemy import select

from src.db.session import async_session_factory
from src.interview_config import get_interview_settings
from src.models.interview_workflow import InterviewGenerationJob
from src.services.interview_jobs import process_one, reconcile_final_screenings

logger = logging.getLogger(__name__)


async def latest_job_status(screening_id: uuid.UUID) -> str:
    async with async_session_factory() as db:
        job = (await db.scalars(select(InterviewGenerationJob).where(
            InterviewGenerationJob.screening_id == screening_id,
        ).order_by(InterviewGenerationJob.created_at.desc(), InterviewGenerationJob.id.desc()).limit(1))).first()
        if job is None:
            return "No job found for this screening."
        return f"Job state: {job.state}; attempts: {job.attempts}; error: {job.error_code or 'none'}"


async def run_once(screening_id: uuid.UUID) -> None:
    processed = await process_one(async_session_factory, screening_id=screening_id)
    print("One matching job attempted." if processed else "No available job for this screening.")
    print(await latest_job_status(screening_id))


async def run():
    settings = get_interview_settings()
    if not settings.enabled:
        raise SystemExit("Set INTERVIEW_ENABLED=true after migrations before starting the worker.")
    ticks = 0
    while True:
        try:
            if ticks % 20 == 0:
                await reconcile_final_screenings(async_session_factory)
            processed = await process_one(async_session_factory)
            ticks += 1
            if not processed:
                await asyncio.sleep(settings.poll_seconds)
        except Exception:
            logger.error("Interview worker database operation failed; retrying without logging private data.")
            await asyncio.sleep(settings.poll_seconds)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description="Process interview generation jobs")
    parser.add_argument("--once", action="store_true", help="Process at most one existing job")
    parser.add_argument("--screening-id", type=uuid.UUID, help="Limit --once to one screening")
    args = parser.parse_args()
    if args.once != (args.screening_id is not None):
        parser.error("Use --once and --screening-id together")
    if args.once:
        if not get_interview_settings().enabled:
            parser.error("INTERVIEW_ENABLED must be true")
        asyncio.run(run_once(args.screening_id))
    else:
        asyncio.run(run())
