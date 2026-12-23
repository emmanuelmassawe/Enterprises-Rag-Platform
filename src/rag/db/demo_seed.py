"""Idempotent seed for the public read-only demo tenant.

Creates the deterministic demo tenant (``settings.demo_quota_tenant_id``),
a read-only API key, one collection, and a small synthetic handbook (five
documents) whose chunks are embedded with the configured embedding adapter.
Synthetic content only — never real customer material (the rule in
``docs/EVALUATION.md``).

Run with::

    make demo-seed

Every run rotates the demo API key and prints it once on stdout (the same
one-time issuance channel as ``rag.db.bootstrap``); feed the printed value to
Vercel as ``DEMO_API_KEY``. Re-running is safe: tenant, collection,
documents and chunks are created only when missing.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import secrets
import sys
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from rag.core.config import DEMO_TENANT_ID, get_settings

_KEY_NAME = "demo-reader"
_COLLECTION_NAME = "Demo Handbook"

# Four short synthetic documents, three chunks each. Content is deliberately
# self-contained so a question about any topic is answerable from a single
# chunk with a stable citation.
_DEMO_DOCUMENTS: list[dict[str, Any]] = [
    {
        "name": "leave-policy.pdf",
        "chunks": [
            {
                "page": 1,
                "section": "Annual leave",
                "content": (
                    "Leave policy: employees are entitled to 20 days of paid "
                    "leave per year. Unused days may carry over up to five days "
                    "into the next calendar year."
                ),
            },
            {
                "page": 2,
                "section": "Sick leave",
                "content": (
                    "Sick leave is recorded separately from annual leave and is "
                    "approved by the team lead. A doctor's note is required for "
                    "absences longer than three consecutive days."
                ),
            },
            {
                "page": 3,
                "section": "Public holidays",
                "content": (
                    "Public holidays observed by the company are paid. When a "
                    "public holiday falls on a weekend, the following workday "
                    "is given as a day in lieu."
                ),
            },
        ],
    },
    {
        "name": "remote-work-policy.pdf",
        "chunks": [
            {
                "page": 1,
                "section": "Eligibility",
                "content": (
                    "Remote work policy: employees may work from home up to three "
                    "days per week after completing their first ninety days. The "
                    "remaining days are spent on site for team collaboration."
                ),
            },
            {
                "page": 2,
                "section": "Approval",
                "content": (
                    "Working from home requires written approval from the direct "
                    "manager. Approval is recorded in the team calendar and is "
                    "reviewed every six months."
                ),
            },
            {
                "page": 3,
                "section": "Equipment",
                "content": (
                    "The company provides a laptop and a monthly home-office "
                    "stipend of fifty dollars for remote employees. Internet costs "
                    "are covered by the employee."
                ),
            },
        ],
    },
    {
        "name": "expense-policy.pdf",
        "chunks": [
            {
                "page": 1,
                "section": "Limits",
                "content": (
                    "Expense policy: individual purchases above two hundred dollars "
                    "require pre-approval. Meals during travel are reimbursed up to "
                    "forty dollars per day with receipts."
                ),
            },
            {
                "page": 2,
                "section": "Submission",
                "content": (
                    "Expense reports must be submitted within thirty days of the "
                    "purchase. Reports submitted after sixty days are rejected "
                    "without review."
                ),
            },
            {
                "page": 3,
                "section": "Travel",
                "content": (
                    " Economy flights are the default for trips under six hours. "
                    "Business class requires director approval before booking."
                ),
            },
        ],
    },
    {
        "name": "security-handbook.pdf",
        "chunks": [
            {
                "page": 1,
                "section": "Access",
                "content": (
                    "Security handbook: access to customer data is granted per "
                    "project and reviewed quarterly. Shared accounts are "
                    "prohibited; every person uses a unique identity."
                ),
            },
            {
                "page": 2,
                "section": "Devices",
                "content": (
                    "All laptops must have full-disk encryption and automatic "
                    "screen lock after five minutes. Missing updates for seven "
                    "days restricts access to internal systems."
                ),
            },
            {
                "page": 3,
                "section": "Incidents",
                "content": (
                    "Suspected security incidents must be reported within one "
                    "hour to the security team. The incident hotline is monitored "
                    "around the clock."
                ),
            },
        ],
    },
    {
        "name": "onboarding-guide.pdf",
        "chunks": [
            {
                "page": 1,
                "section": "First week",
                "content": (
                    "Onboarding: the first week covers tooling setup, the team "
                    "charter, and a guided tour of the knowledge base. New "
                    "hires are paired with an onboarding buddy."
                ),
            },
            {
                "page": 2,
                "section": "Probation",
                "content": (
                    "The probation period lasts three months with check-ins at "
                    "day thirty, day sixty, and day ninety. Feedback is written "
                    "and shared with the employee."
                ),
            },
            {
                "page": 3,
                "section": "Benefits",
                "content": (
                    "Benefits enrollment closes thirty days after the start "
                    "date. The learning budget of five hundred dollars per year "
                    "activates after the first completed quarter."
                ),
            },
        ],
    },
]


def _digest(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


async def seed(database_url: str, embedder: Any, dimensions: int) -> dict[str, str]:
    """Create (or refresh) the demo tenant; returns the one-time key output."""
    engine = create_async_engine(
        database_url,
        pool_size=1,
        max_overflow=0,
        pool_timeout=5,
        connect_args={"timeout": 3, "command_timeout": 30},
    )
    secret = secrets.token_urlsafe(32)
    key_id = uuid4()
    try:
        async with engine.begin() as connection:
            await connection.execute(
                text(
                    "INSERT INTO tenants (id, name) VALUES (:id, 'demo') "
                    "ON CONFLICT (id) DO NOTHING"
                ),
                {"id": DEMO_TENANT_ID},
            )
            existing = (
                await connection.execute(
                    text(
                        "SELECT id FROM api_keys WHERE tenant_id = :tid AND name = :name "
                        "AND revoked_at IS NULL"
                    ),
                    {"tid": DEMO_TENANT_ID, "name": _KEY_NAME},
                )
            ).first()
            digest = _digest(secret)
            if existing is not None:
                # Rotate so every run has a fresh one-time secret to publish.
                key_id = existing.id
                await connection.execute(
                    text("UPDATE api_keys SET secret_hash = :digest WHERE id = :kid"),
                    {"digest": digest, "kid": key_id},
                )
            else:
                await connection.execute(
                    text(
                        "INSERT INTO api_keys (id, tenant_id, name, secret_hash, scopes) "
                        "VALUES (:kid, :tid, :name, :hash, '[\"read\"]'::jsonb)"
                    ),
                    {"kid": key_id, "tid": DEMO_TENANT_ID, "name": _KEY_NAME, "hash": digest},
                )
            collection_id = await _ensure_collection(connection)
            await _ensure_documents(connection, collection_id, embedder, dimensions)
    finally:
        await engine.dispose()
    return {
        "tenant_id": str(DEMO_TENANT_ID),
        "api_key_id": str(key_id),
        "api_key": f"rag.{DEMO_TENANT_ID}.{key_id}.{secret}",
        "collection": _COLLECTION_NAME,
        "documents": str(len(_DEMO_DOCUMENTS)),
    }


async def _ensure_collection(connection: AsyncConnection) -> UUID:
    row = (
        await connection.execute(
            text("SELECT id FROM collections WHERE tenant_id = :tid AND name = :name"),
            {"tid": DEMO_TENANT_ID, "name": _COLLECTION_NAME},
        )
    ).first()
    if row is not None:
        return UUID(str(row.id))
    collection_id = uuid4()
    await connection.execute(
        text(
            "INSERT INTO collections (id, tenant_id, name, description) "
            "VALUES (:cid, :tid, :name, :desc)"
        ),
        {
            "cid": collection_id,
            "tid": DEMO_TENANT_ID,
            "name": _COLLECTION_NAME,
            "desc": "Synthetic handbook for the public read-only demo.",
        },
    )
    return collection_id


async def _ensure_documents(
    connection: AsyncConnection, collection_id: UUID, embedder: Any, dimensions: int
) -> None:
    existing = {
        row.name
        for row in (
            await connection.execute(
                text("SELECT name FROM documents WHERE tenant_id = :tid AND collection_id = :cid"),
                {"tid": DEMO_TENANT_ID, "cid": collection_id},
            )
        ).all()
    }
    for document in _DEMO_DOCUMENTS:
        if document["name"] in existing:
            continue
        chunks = document["chunks"]
        joined = "\n".join(chunk["content"] for chunk in chunks)
        document_id = uuid4()
        await connection.execute(
            text(
                "INSERT INTO documents (id, tenant_id, collection_id, content_hash, name, status)"
                " VALUES (:did, :tid, :cid, :hash, :name, 'ready')"
            ),
            {
                "did": document_id,
                "tid": DEMO_TENANT_ID,
                "cid": collection_id,
                "hash": _digest(joined),
                "name": document["name"],
            },
        )
        vectors = await embedder.embed([chunk["content"] for chunk in chunks])
        if len(vectors) != len(chunks):
            raise RuntimeError("embedding provider returned the wrong vector count")
        for ordinal, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True)):
            literal = "[" + ",".join(f"{float(value):.8f}" for value in vector) + "]"
            await connection.execute(
                text(
                    "INSERT INTO chunks (id, tenant_id, document_id, collection_id, ordinal,"
                    " content, embedding, embedding_dimensions, page, section, status, source)"
                    " VALUES (:kid, :tid, :did, :cid, :ordinal, :content,"
                    " CAST(:embedding AS vector), :dims, :page, :section, 'ready', 'seed')"
                ),
                {
                    "kid": uuid4(),
                    "tid": DEMO_TENANT_ID,
                    "did": document_id,
                    "cid": collection_id,
                    "ordinal": ordinal,
                    "content": chunk["content"],
                    "embedding": literal,
                    "dims": dimensions,
                    "page": chunk["page"],
                    "section": chunk["section"],
                },
            )


def _embedder() -> tuple[Any, int]:
    settings = get_settings()
    if settings.embedding_api_key is None:
        raise RuntimeError("EMBEDDING_API_KEY is required to seed the demo handbook")
    from rag.adapters.embeddings.gemini import GeminiEmbeddings

    return (
        GeminiEmbeddings(
            api_key=settings.embedding_api_key.get_secret_value(),
            model=settings.embedding_model,
            dimensions=settings.embedding_dimensions,
            timeout_seconds=settings.embedding_timeout_seconds,
        ),
        settings.embedding_dimensions,
    )


async def _main(database_url: str | None) -> None:
    settings = get_settings()
    dsn = database_url or (
        settings.migration_database_url.get_secret_value()
        if settings.migration_database_url
        else None
    )
    if not dsn:
        raise RuntimeError(
            "MIGRATION_DATABASE_URL (or --database-url) is required for demo seeding"
        )
    embedder, dimensions = _embedder()
    try:
        output = await seed(dsn, embedder, dimensions)
    finally:
        close = getattr(embedder, "close", None)
        if close is not None:
            await close()
    # stdout is the one-time issuance channel (same contract as bootstrap).
    sys.stdout.write(json.dumps(output, indent=2) + "\n")  # noqa: T201


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed the public read-only demo tenant")
    parser.add_argument("--database-url", default=None, help="Override MIGRATION_DATABASE_URL")
    args = parser.parse_args()
    asyncio.run(_main(args.database_url))


if __name__ == "__main__":
    main()
