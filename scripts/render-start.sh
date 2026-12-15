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

MIGRATION_DATABASE_URL="$DATABASE_URL" alembic upgrade head
arq rag.workers.ingestion.WorkerSettings &
exec uvicorn rag.composition:app --app-dir src --host 0.0.0.0 --port "${PORT:-10000}" --no-server-header
