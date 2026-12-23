"""Seed a throwaway tenant and admin API key for the Playwright E2E suite.

Connects with DATABASE_URL (the CI migration credentials) and prints shell
assignments for the E2E job to evaluate:

    eval "$(uv run python scripts/e2e_seed.py)"

The generated token only exists for the lifetime of the ephemeral CI
database; it is printed so the workflow can hand it to both the FastAPI
bearer tests and the Next.js identity directory without any secret in git.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
import uuid

TENANT_ID = uuid.UUID("6e2f1c7a-4d1e-4b9a-8c3f-9a2e51d7b001")
# Deterministic public-demo tenant (matches rag.core.config.DEMO_TENANT_ID).
DEMO_TENANT_ID = uuid.UUID("809ea3be-7f30-50a1-819f-83a7f7614696")
E2E_EMAIL = "admin@e2e.test"

_DEMO_CHUNKS = [
    (
        "Employees are entitled to 20 days of paid leave per year. "
        "Unused days may carry over up to five days into the next calendar year."
    ),
    (
        "Employees may work from home up to three days per week after the "
        "first ninety days, with written approval from the direct manager."
    ),
]


async def _seed_demo(conn: "asyncpg.Connection") -> str:
    """Read-only demo tenant + synthetic handbook; returns the demo token."""
    from rag.adapters.embeddings.mock import MockEmbeddings

    await conn.execute(
        "INSERT INTO tenants(id, name) VALUES($1, 'demo') ON CONFLICT (id) DO NOTHING",
        DEMO_TENANT_ID,
    )
    await conn.execute("SELECT set_config('app.tenant_id', $1, false)", str(DEMO_TENANT_ID))
    demo_secret = secrets.token_urlsafe(32)
    demo_key_id = uuid.uuid4()
    await conn.execute(
        """
        INSERT INTO api_keys(id, tenant_id, name, secret_hash, scopes)
        VALUES($1, $2, 'demo-reader', $3, '["read"]'::jsonb)
        """,
        demo_key_id,
        DEMO_TENANT_ID,
        hashlib.sha256(demo_secret.encode("ascii")).hexdigest(),
    )
    collection_id = uuid.uuid4()
    await conn.execute(
        "INSERT INTO collections(id, tenant_id, name, description) VALUES($1, $2, $3, $4)",
        collection_id,
        DEMO_TENANT_ID,
        "Demo Handbook",
        "Synthetic handbook for the public read-only demo.",
    )
    document_id = uuid.uuid4()
    joined = "\n".join(_DEMO_CHUNKS)
    await conn.execute(
        """
        INSERT INTO documents(id, tenant_id, collection_id, content_hash, name, status)
        VALUES($1, $2, $3, $4, 'leave-policy.pdf', 'ready')
        """,
        document_id,
        DEMO_TENANT_ID,
        collection_id,
        hashlib.sha256(joined.encode("utf-8")).hexdigest(),
    )
    vectors = await MockEmbeddings(768).embed(_DEMO_CHUNKS)
    for ordinal, (content, vector) in enumerate(zip(_DEMO_CHUNKS, vectors, strict=True)):
        literal = "[" + ",".join(f"{value:.8f}" for value in vector) + "]"
        await conn.execute(
            """
            INSERT INTO chunks(
                id, tenant_id, document_id, collection_id, ordinal, content,
                embedding, embedding_dimensions, page, section, status, source
            ) VALUES($1, $2, $3, $4, $5, $6, $7::vector, 768, $8, $9, 'ready', 'seed')
            """,
            uuid.uuid4(),
            DEMO_TENANT_ID,
            document_id,
            collection_id,
            ordinal,
            content,
            literal,
            ordinal + 1,
            "Annual leave" if ordinal == 0 else "Remote work",
        )
    return f"rag.{DEMO_TENANT_ID}.{demo_key_id}.{demo_secret}"


async def main() -> None:
    dsn = os.environ["DATABASE_URL"]
    if dsn.startswith("postgresql+asyncpg://"):
        dsn = "postgresql://" + dsn[len("postgresql+asyncpg://") :]
    import asyncpg

    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(
            "INSERT INTO tenants(id, name) VALUES($1, 'e2e-suite') ON CONFLICT (id) DO NOTHING",
            TENANT_ID,
        )
        await conn.execute("SELECT set_config('app.tenant_id', $1, false)", str(TENANT_ID))
        secret = secrets.token_urlsafe(32)
        key_id = uuid.uuid4()
        digest = hashlib.sha256(secret.encode("ascii")).hexdigest()
        await conn.execute(
            """
            INSERT INTO api_keys(id, tenant_id, name, secret_hash, scopes)
            VALUES($1, $2, 'e2e-admin', $3, '["read", "write", "admin"]'::jsonb)
            ON CONFLICT (id) DO NOTHING
            """,
            key_id,
            TENANT_ID,
            digest,
        )
        demo_token = await _seed_demo(conn)
    finally:
        await conn.close()
    token = f"rag.{TENANT_ID}.{key_id}.{secret}"
    directory = {E2E_EMAIL: {"api_key": token, "role": "admin"}}
    # This script's contract IS its stdout (shell assignments for CI).
    print(f"E2E_API_TOKEN={token}")  # noqa: T201
    print(f"WEB_IDENTITY_DIRECTORY_JSON={json.dumps(directory, separators=(',', ':'))}")  # noqa: T201
    print(f"DEMO_API_KEY={demo_token}")  # noqa: T201


if __name__ == "__main__":
    asyncio.run(main())
