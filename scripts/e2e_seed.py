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
E2E_EMAIL = "admin@e2e.test"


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
    finally:
        await conn.close()
    token = f"rag.{TENANT_ID}.{key_id}.{secret}"
    directory = {E2E_EMAIL: {"api_key": token, "role": "admin"}}
    # This script's contract IS its stdout (shell assignments for CI).
    print(f"E2E_API_TOKEN={token}")  # noqa: T201
    print(f"WEB_IDENTITY_DIRECTORY_JSON={json.dumps(directory, separators=(',', ':'))}")  # noqa: T201


if __name__ == "__main__":
    asyncio.run(main())
