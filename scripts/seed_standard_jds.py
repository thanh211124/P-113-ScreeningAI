"""CLI seed thư viện JD chuẩn vào PostgreSQL (Neon pgvector + JSONB fallback).

Chạy:
    python -m scripts.seed_standard_jds
    python -m scripts.seed_standard_jds --no-embeddings
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from src.db.session import async_session_factory
from src.services.jd_rag_service import seed_standard_jds


async def _main(compute_embeddings: bool, force_recompute: bool) -> int:
    async with async_session_factory() as db:
        count = await seed_standard_jds(
            db,
            compute_embeddings=compute_embeddings,
            force_recompute=force_recompute,
        )
    print(
        f"Seeded {count} standard JD templates "
        f"(compute_embeddings={compute_embeddings}, force_recompute={force_recompute})."
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed standard JD library for RAG.")
    parser.add_argument(
        "--no-embeddings",
        action="store_true",
        help="Chỉ upsert nội dung chuẩn vào DB, không gọi OpenAI Embeddings API.",
    )
    parser.add_argument(
        "--force-recompute",
        action="store_true",
        help="Tính lại toàn bộ embedding_vec bằng text-embedding-3-small ngay cả khi bản ghi đã có vector.",
    )
    args = parser.parse_args()
    return asyncio.run(
        _main(
            compute_embeddings=not args.no_embeddings,
            force_recompute=args.force_recompute,
        )
    )


if __name__ == "__main__":
    sys.exit(main())
