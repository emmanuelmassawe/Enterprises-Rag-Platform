"""Revocation behavior against real Postgres and Redis.

CI's quality job provides both services and runs migrations before the
suite, so these tests execute there and skip elsewhere (local runs have no
DATABASE_URL/REDIS_URL). They cover the reviewer scenario end to end:
content is indexed and served, access is removed inside the same tenant,
and the very next question must not surface it — no stale cache, no lagging
index. A second test proves a foreign tenant cannot query another tenant's
collection even when it passes the collection id explicitly.
"""

from __future__ import annotations

import os
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text

from rag.adapters.postgres.query import PostgresQueryRepository
from rag.adapters.redis.query_cache import RedisQueryCache
from rag.db.session import Database
from rag.domain.ports.query import GeneratedClaim, GenerationResult
from rag.services.ingestion import HeuristicInjectionDetector
from rag.services.query import QueryService

_DATABASE_URL = os.environ.get("DATABASE_URL", "")
_REDIS_URL = os.environ.get("REDIS_URL", "")

pytestmark = pytest.mark.skipif(
    not (_DATABASE_URL.startswith("postgresql+asyncpg://") and _REDIS_URL.startswith("redis://")),
    reason="revocation integration test requires DATABASE_URL and REDIS_URL (set in CI)",
)

_DIMS = 8
# Unit vector so cosine similarity against the seeded embedding is exactly 1.0.
_VECTOR_LITERAL = "[" + ",".join(["1.0"] + ["0.0"] * (_DIMS - 1)) + "]"


class _Embeddings:
    async def embed(self, contents: list[str]) -> list[list[float]]:
        return [[1.0] + [0.0] * (_DIMS - 1) for _ in contents]


class _Generator:
    """Records whether the provider was consulted for an answer."""

    def __init__(self, chunk_id: UUID) -> None:
        self.chunk_id = chunk_id
        self.user_content = ""

    async def generate(self, system_instruction: str, user_content: str) -> GenerationResult:
        self.user_content = user_content
        return GenerationResult(
            claims=(GeneratedClaim("Annual leave is available.", (str(self.chunk_id),)),),
            refusal_code=None,
            input_tokens=10,
            output_tokens=5,
            model="gen-integration",
            fallback_used=False,
        )

    async def close(self) -> None:
        return None


def _service(database: Database, cache: RedisQueryCache, generator: _Generator) -> QueryService:
    return QueryService(
        PostgresQueryRepository(database, _DIMS),
        _Embeddings(),
        generator,
        cache,
        HeuristicInjectionDetector(),
        embedding_model="embed-integration",
        embedding_dimensions=_DIMS,
        generation_model="gen-integration",
        minimum_similarity=0.05,
        context_token_budget=400,
        max_output_tokens=400,
        cache_ttl_seconds=60,
    )


async def _seed_tenant(database: Database, label: str) -> tuple[UUID, UUID]:
    tenant_id = uuid4()
    key_id = uuid4()
    async with database.session() as session:
        await session.execute(
            text("INSERT INTO tenants (id, name) VALUES (:tid, :name)"),
            {"tid": tenant_id, "name": f"revocation-{label}-{tenant_id.hex[:8]}"},
        )
        await session.execute(
            text(
                "INSERT INTO api_keys (id, tenant_id, name, secret_hash, scopes) "
                "VALUES (:kid, :tid, :name, :hash, '[\"read\"]'::jsonb)"
            ),
            {"kid": key_id, "tid": tenant_id, "name": f"{label}-key", "hash": uuid4().hex},
        )
    return tenant_id, key_id


async def _seed_content(database: Database, tenant_id: UUID) -> tuple[UUID, UUID]:
    """Create a collection with one document and one indexed chunk."""
    collection_id = uuid4()
    document_id = uuid4()
    chunk_id = uuid4()
    async with database.session() as session:
        await session.execute(
            text("INSERT INTO collections (id, tenant_id, name) VALUES (:cid, :tid, :name)"),
            {"cid": collection_id, "tid": tenant_id, "name": f"col-{collection_id.hex[:8]}"},
        )
        await session.execute(
            text(
                "INSERT INTO documents (id, tenant_id, collection_id, content_hash, name, status)"
                " VALUES (:did, :tid, :cid, :hash, :name, 'ready')"
            ),
            {
                "did": document_id,
                "tid": tenant_id,
                "cid": collection_id,
                "hash": uuid4().hex,
                "name": "handbook.pdf",
            },
        )
        await session.execute(
            text(
                "INSERT INTO chunks (id, tenant_id, document_id, collection_id, ordinal, content,"
                " embedding, embedding_dimensions) "
                "VALUES (:kid, :tid, :did, :cid, 0, :content,"
                " CAST(:embedding AS vector), :dims)"
            ),
            {
                "kid": chunk_id,
                "tid": tenant_id,
                "did": document_id,
                "cid": collection_id,
                "content": "Annual leave is available to all staff members.",
                "embedding": _VECTOR_LITERAL,
                "dims": _DIMS,
            },
        )
    return collection_id, chunk_id


async def test_revoked_content_disappears_on_the_next_question() -> None:
    """Index → serve → cache → restrict → re-ask: the answer must not survive."""
    database = Database(_DATABASE_URL)
    cache = RedisQueryCache(_REDIS_URL, os.environ.get("CACHE_REDIS_URL") or _REDIS_URL)
    try:
        tenant_id, key_id = await _seed_tenant(database, "a")
        collection_id, chunk_id = await _seed_content(database, tenant_id)
        generator = _Generator(chunk_id)
        service = _service(database, cache, generator)
        request: dict[str, object] = {
            "tenant_id": tenant_id,
            "key_id": key_id,
            "question": "What does the handbook say about leave?",
            "collection_ids": [collection_id],
            "top_k": 4,
            "filters": {},
        }

        first = await service.answer(request_id=f"req-{uuid4().hex[:8]}", **request)
        assert first.refusal is None and first.answer
        assert first.citations and first.citations[0].chunk_id == str(chunk_id)

        # Same question again while access is intact: served from the tenant cache.
        generator.user_content = ""
        cached_call = await service.answer(request_id=f"req-{uuid4().hex[:8]}", **request)
        assert cached_call.answer == first.answer
        assert generator.user_content == "", "cache hit must not consult the provider"

        # Revoke: the chunk becomes restricted (quarantine path) and the tenant
        # epoch bumps exactly as the delete/quarantine handlers do in production.
        async with database.session() as session:
            await session.execute(
                text(
                    "UPDATE chunks SET quarantined = true, quarantine_status = 'pending' "
                    "WHERE tenant_id = :tid AND id = :kid"
                ),
                {"tid": tenant_id, "kid": chunk_id},
            )
        await cache.invalidate_tenant(tenant_id)

        generator.user_content = ""
        second = await service.answer(request_id=f"req-{uuid4().hex[:8]}", **request)
        assert second.refusal is not None
        assert second.refusal["code"] == "insufficient_evidence"
        assert generator.user_content == "", "a revoked chunk must never reach the provider"
    finally:
        await cache.close()
        await database.engine.dispose()


async def test_foreign_tenant_collection_scope_yields_nothing() -> None:
    """Passing another tenant's collection id must not leak its content."""
    database = Database(_DATABASE_URL)
    cache = RedisQueryCache(_REDIS_URL, os.environ.get("CACHE_REDIS_URL") or _REDIS_URL)
    try:
        tenant_a, _ = await _seed_tenant(database, "owner")
        collection_a, _ = await _seed_content(database, tenant_a)
        tenant_b, key_b = await _seed_tenant(database, "intruder")
        generator = _Generator(uuid4())
        service = _service(database, cache, generator)

        result = await service.answer(
            tenant_id=tenant_b,
            key_id=key_b,
            request_id=f"req-{uuid4().hex[:8]}",
            question="What does the handbook say about leave?",
            collection_ids=[collection_a],
            top_k=4,
            filters={},
        )
        assert result.refusal is not None
        assert result.refusal["code"] == "insufficient_evidence"
        assert generator.user_content == "", "cross-tenant scope must not reach the provider"
    finally:
        await cache.close()
        await database.engine.dispose()
