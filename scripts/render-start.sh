#!/bin/sh
# Render start command for the free-tier rag-api service.
#
# Free plans do not support preDeployCommand, so migrations run here before
# the API boots. The ARQ ingestion worker runs alongside uvicorn because
# Render has no free instance type for background workers.
#
# Kept as a file (rather than an inline dockerCommand) so the YAML carries no
# quotes or shell operators that a deploy layer could mangle.
set -eu

# Mirror scripts/postgres/init_roles.sql and CI: the migrations grant
# privileges to the least-privilege runtime role, so it must exist first.
# Idempotent — skipped when the role is already present.
export MIGRATION_DATABASE_URL="$DATABASE_URL"
python - <<'PY'
import asyncio
import os

import asyncpg


async def main() -> None:
    dsn = os.environ["MIGRATION_DATABASE_URL"]
    prefix = "postgresql+asyncpg://"
    if dsn.startswith(prefix):
        dsn = "postgresql://" + dsn[len(prefix) :]
    conn = await asyncpg.connect(dsn)
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = 'rag_runtime'")
        if not exists:
            await conn.execute(
                "CREATE ROLE rag_runtime LOGIN NOSUPERUSER NOCREATEDB "
                "NOCREATEROLE NOINHERIT NOBYPASSRLS"
            )
        database = await conn.fetchval("SELECT quote_ident(current_database())")
        await conn.execute(f"GRANT CONNECT ON DATABASE {database} TO rag_runtime")
    finally:
        await conn.close()


asyncio.run(main())
PY

alembic upgrade head
arq rag.workers.ingestion.WorkerSettings &
exec uvicorn rag.composition:app --app-dir src --host 0.0.0.0 --port "${PORT:-10000}" --no-server-header
