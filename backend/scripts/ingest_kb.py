"""Explicit, repeatable CLI script to ingest Alumnx-AI-Labs-Overview.pdf into Postgres/SQLite.

Usage:
  backend/.venv/bin/python -m backend.scripts.ingest_kb --force
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.config import get_settings  # noqa: E402
from backend.app.database import init_schema  # noqa: E402
from backend.app.services.providers import create_embedding_provider  # noqa: E402
from backend.app.services.rag import ensure_kb_indexed  # noqa: E402


async def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest Alumnx Knowledge Base PDF into database.")
    parser.add_argument("--force", action="store_true", help="Re-embed and replace existing chunks for this model.")
    args = parser.parse_args()

    cfg = get_settings()
    if not cfg.is_postgres:
        init_schema(cfg)
    embedder = create_embedding_provider(cfg)
    count = await ensure_kb_indexed(embedder, cfg, force=args.force)
    print(f"Indexed {count} chunks using {cfg.embedding_provider}:{cfg.active_embed_model}.")


if __name__ == "__main__":
    asyncio.run(main())
