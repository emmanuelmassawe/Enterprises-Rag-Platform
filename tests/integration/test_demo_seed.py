"""Demo seed idempotency against real Postgres (runs in CI with the rest).

The seed must be safe to re-run: one tenant, one collection, five documents
and fifteen chunks no matter how many times it executes, with the read-only
key rotated on every run so stdout stays the one-time issuance channel.
Embeddings are faked — the demo's real vectors are produced at deploy time
by ``make demo-seed`` with the configured provider.
"""

from __future__ import annotations

import os
from uuid import UUID

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from rag.core.config import DEMO_TENANT_ID
from rag.db.demo_seed import seed

_DATABASE_URL = os.environ.get("DATABASE_URL", "")

pytestmark = pytest.mark.skipif(
    not _DATABASE_URL.startswith("postgresql+asyncpg://"),
    reason="demo seed integration test requires DATABASE_URL (set in CI)",
)

_DIMS = 16


class _FakeEmbeddings:
    async def embed(self, contents: list[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * (_DIMS - 1) for _ in contents]


async def test_demo_seed_is_idempotent_and_read_only() -> None:
    first = await seed(_DATABASE_URL, _FakeEmbeddings(), _DIMS)
    second = await seed(_DATABASE_URL, _FakeEmbeddings(), _DIMS)

    assert first["tenant_id"] == second["tenant_id"] == str(DEMO_TENANT_ID)
    assert first["api_key"].startswith(f"rag.{DEMO_TENANT_ID}.")
    assert first["api_key"] != second["api_key"], "each run must rotate the one-time key"

    engine = create_async_engine(_DATABASE_URL, pool_size=1, max_overflow=0)
    try:
        async with engine.connect() as connection:
            counts = {}
            for name, query in {
                "tenants": "SELECT count(*) FROM tenants WHERE id = :tid",
                "collections": "SELECT count(*) FROM collections WHERE tenant_id = :tid",
                "documents": "SELECT count(*) FROM documents WHERE tenant_id = :tid",
                "chunks": "SELECT count(*) FROM chunks WHERE tenant_id = :tid",
                "keys": (
                    "SELECT count(*) FROM api_keys WHERE tenant_id = :tid "
                    "AND name = 'demo-reader' AND revoked_at IS NULL"
                ),
                "ready_chunks": (
                    "SELECT count(*) FROM chunks WHERE tenant_id = :tid"
                    " AND quarantine_status = 'clear'"
                ),
            }.items():
                row = (await connection.execute(text(query), {"tid": DEMO_TENANT_ID})).first()
                counts[name] = row[0]
            scopes = (
                await connection.execute(
                    text(
                        "SELECT scopes::text FROM api_keys "
                        "WHERE tenant_id = :tid AND name = 'demo-reader'"
                    ),
                    {"tid": DEMO_TENANT_ID},
                )
            ).first()
            dims = (
                await connection.execute(
                    text(
                        "SELECT count(*) FROM chunks WHERE tenant_id = :tid"
                        " AND embedding_dimensions = :dims AND embedding IS NOT NULL"
                    ),
                    {"tid": DEMO_TENANT_ID, "dims": _DIMS},
                )
            ).first()
    finally:
        await engine.dispose()

    assert counts["tenants"] == 1
    assert counts["collections"] == 1
    assert counts["documents"] == 5
    assert counts["chunks"] == 15
    assert counts["keys"] == 1, "re-runs must not pile up active demo keys"
    assert counts["ready_chunks"] == 15, "retrieval only serves non-quarantined chunks"
    assert scopes is not None and scopes[0] == '["read"]', "demo key must stay read-only"
    assert dims is not None and dims[0] == 15
    assert UUID(first["tenant_id"]) == DEMO_TENANT_ID
