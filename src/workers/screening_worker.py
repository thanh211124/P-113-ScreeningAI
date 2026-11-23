"""Dedicated Background Worker cho trích xuất & chấm điểm CV.

Chạy độc lập ngoài tiến trình API:
    uv run python -m src.workers.screening_worker
Hoặc xử lý 1 item (debug/test):
    uv run python -m src.workers.screening_worker --once
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import uuid

from src.db.session import async_session_factory
from src.services.screening_worker_service import process_one_extraction_item, run_screening_worker_loop


async def _run_once(batch_id: uuid.UUID | None = None) -> None:
    processed = await process_one_extraction_item(async_session_factory, batch_id=batch_id)
    print("Processed 1 CV extraction item." if processed else "No queued CV extraction items found.")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
    parser = argparse.ArgumentParser(description="Dedicated CV Extraction & Screening Background Worker")
    parser.add_argument("--once", action="store_true", help="Process at most one queued item and exit")
    parser.add_argument("--batch-id", type=uuid.UUID, default=None, help="Optional batch UUID filter for --once")
    args = parser.parse_args()

    if args.once:
        asyncio.run(_run_once(batch_id=args.batch_id))
    else:
        asyncio.run(run_screening_worker_loop(async_session_factory))


if __name__ == "__main__":
    main()
