# Deployment: Render (API) + Vercel (web)

This guide puts the platform live on **Render's free tier** and the Next.js workspace on **Vercel's Hobby plan** for **$0/month**, using the checked-in [`render.yaml`](../render.yaml) Blueprint.

```mermaid
flowchart LR
  Browser[Browser session] --> Vercel[Next.js BFF on Vercel]
  Google[Google OIDC] --> Vercel
  Vercel -->|server-only API key| API[FastAPI on Render]
  API --> DB[(Render Postgres + pgvector)]
  API --> Redis[(Render Key Value)]
  API -. ingestion jobs .-> Worker[ARQ worker inside rag-api]
```

- **Render** (`render.yaml`): `rag-api` (free web service, Docker, `frankfurt`) runs migrations, the ARQ ingestion worker and uvicorn in one container; `rag-db` (free Postgres 17); `rag-redis` (free Key Value). Render has **no free instance type for background workers**, which is why the worker is merged into the API container — the [upgrade path](#upgrade-path) splits it out.
- **Vercel** (`web/`): the App Router workspace with Google sign-in and the server-side BFF. The browser only ever talks to Vercel; the BFF attaches the API key server-side, so the Render API needs no CORS configuration.

## Prerequisites

- This repository pushed to GitHub.
- A [Render](https://dashboard.render.com/) account (Hobby plan, no card required).
- A [Vercel](https://vercel.com/) account (Hobby plan, no card required).
- A **Gemini API key** (embeddings and answer generation; one key serves both).
- **Google OAuth credentials** (Google Cloud Console → *APIs & Services* → *Credentials* → *Create OAuth client ID → Web application*). Add the authorised redirect URI after step 4 gives you the Vercel domain:
  `https://<YOUR-VERCEL-DOMAIN>/api/auth/callback/google`
- Python 3.12 and [uv](https://docs.astral.sh/uv/) locally, for the one-time bootstrap in step 2.

## 1. Deploy the API on Render

1. Push your branch to GitHub.
2. Render Dashboard → **New → Blueprint** → connect `emmanuelmassawe/Enterprises-Rag-Platform` → select your branch.
3. Render reads `render.yaml` and lists `rag-api`, `rag-db` and `rag-redis`. When prompted for **`EMBEDDING_API_KEY`**, paste your Gemini key. Create the Blueprint.
4. Wait for the first deploy (a few minutes). The health check is `/readyz`.
5. Copy the **rag-api** public URL (e.g. `https://rag-api-xxxx.onrender.com`) and verify:
   ```sh
   curl https://rag-api-xxxx.onrender.com/healthz
   ```
   A free instance sleeps after 15 minutes idle, so the first request after idle can take ~50 seconds.

## 2. Bootstrap the first tenant (one-time)

This issues the admin API key that your Google identity will map to in the web workspace. The key is printed **once**.

1. In Render: **rag-db → Connect → External Database URL** (it starts with `postgres://…?sslmode=require`; the app normalises this URL automatically).
2. From the repository root:
   ```sh
   uv sync --all-groups
   MIGRATION_DATABASE_URL='<PASTE_THE_EXTERNAL_URL>' uv run python -m rag.db.bootstrap --tenant-name "My tenant"
   ```
3. Save the printed JSON. The `api_key` looks like `rag.<uuid>.<uuid>.<secret>`.

## 3. Configure Google OAuth

In the OAuth client created in *Prerequisites*, add the redirect URI `https://<YOUR-VERCEL-DOMAIN>/api/auth/callback/google`. If you do not know the Vercel domain yet, continue to step 4 — you will get it during import — and add the URI before the first sign-in.

## 4. Deploy the web workspace on Vercel

1. Vercel Dashboard → **Add New → Project** → import this repository → set **Root Directory** to `web` (framework preset: Next.js).
2. Add the environment variables (Project → Settings → Environment Variables):

   | Variable | Value |
   |---|---|
   | `APP_ORIGIN` | `https://<YOUR-VERCEL-DOMAIN>` — must match the browser origin **exactly** (CSRF checks) |
   | `RAG_API_URL` | The Render API URL from step 1, e.g. `https://rag-api-xxxx.onrender.com` |
   | `AUTH_URL` | `https://<YOUR-VERCEL-DOMAIN>` |
   | `AUTH_TRUST_HOST` | `true` |
   | `AUTH_SECRET` | `openssl rand -base64 32` (paste the output) |
   | `AUTH_GOOGLE_ID` | Google OAuth client ID |
   | `AUTH_GOOGLE_SECRET` | Google OAuth client secret |
   | `WEB_IDENTITY_DIRECTORY_JSON` | See below — protected secret |
   | `RELEASE_VERSION` | e.g. `vercel` |

   `WEB_IDENTITY_DIRECTORY_JSON` is a single-line JSON object mapping each approved Google email to its API key and role (use the key from step 2):

   ```json
   {"your.name@gmail.com":{"api_key":"rag.<uuid>.<uuid>.<secret>","role":"admin"}}
   ```

   Roles are `viewer`, `editor` or `admin`. Each email needs its own API key.

3. Deploy. Open the Vercel URL and **Sign in with Google** using an email listed in the identity directory.

## 5. Verify end to end

1. Create a collection and upload a small PDF.
2. Watch the job reach *succeeded* in the jobs view (the ingestion worker runs inside `rag-api`; its logs appear in the same Render log stream).
3. Ask a question in chat and confirm a streamed answer with citations.

## Free-tier limitations

| Limitation | Impact | Mitigation |
|---|---|---|
| Web service sleeps after 15 min idle | ~50 s cold start | Upgrade to `0.5c-512mb` ($7/mo) |
| Free Postgres expires **30 days** after creation | Data becomes inaccessible, then deleted after a 14-day grace period | Upgrade to `0.1c-256mb` ($6/mo) or export the data before day 30 |
| Free Key Value does not persist | Queue, cache and rate-limit state reset on restart | Upgrade to `256mb` ($10/mo) |
| Worker shares the API container | API restarts also restart ingestion; no graceful ARQ shutdown | [Split the worker](#upgrade-path) |
| Local blob backend | Uploaded PDFs are lost on every redeploy | S3-compatible bucket + `BLOB_*` variables |
| 750 free instance hours per workspace per month | All free services suspend if exhausted | — |
| 5 GB outbound bandwidth per month | — | — |
| 512 MB RAM shared by API + worker | Heavy ingestion may OOM | Lower `INGESTION_MAX_CONCURRENCY` or upgrade |

## Upgrade path

When you are ready to pay (or to run a proper staging profile):

1. **Split the ingestion worker.** Remove the `arq … &` line from `scripts/render-start.sh` (and point `dockerCommand` back at `uvicorn`), optionally moving migrations into `preDeployCommand`, which paid plans support, then add a dedicated worker:
   ```yaml
   - type: worker
     name: rag-worker
     runtime: docker
     region: frankfurt
     plan: 0.5c-512mb
     dockerCommand: arq rag.workers.ingestion.WorkerSettings
     envVars:
       - fromGroup: rag-runtime
       - key: DATABASE_URL
         fromDatabase: { name: rag-db, property: connectionString }
       - key: REDIS_URL
         fromService: { type: keyvalue, name: rag-redis, property: connectionString }
       - key: CACHE_REDIS_URL
         fromService: { type: keyvalue, name: rag-redis, property: connectionString }
       - key: EMBEDDING_API_KEY
         sync: false
   ```
2. **Move to `staging`/`production`.** Set `APP_ENV` in the `rag-runtime` group once private S3 storage is configured (`BLOB_BACKEND=s3`, `BLOB_BUCKET`, `BLOB_ENDPOINT_URL`, `BLOB_REGION`, `BLOB_ACCESS_KEY_ID`, `BLOB_SECRET_ACCESS_KEY` — endpoints must be HTTPS). The settings validator rejects staging/production without these on purpose.
3. **Lock down the database.** Remove the open IP allow list on `rag-db` once you no longer bootstrap from a local machine.
4. **Split Redis.** For queue/cache isolation, add a second Key Value instance with `maxmemoryPolicy: allkeys-lru` for `CACHE_REDIS_URL` (queue state keeps `noeviction`).

## Troubleshooting

- **Deploy fails at the health check** — read the `rag-api` logs: migrations run inside the start command, and `MIGRATION_DATABASE_URL` is derived from `DATABASE_URL`. A non-zero migration exit fails the deploy by design.
- **Sign-in rejected or workspace returns 401** — the Google email must appear in `WEB_IDENTITY_DIRECTORY_JSON`, and the account's Google profile must have `email_verified`.
- **Writes return `csrf_origin_rejected` (403)** — `APP_ORIGIN` does not exactly equal the browser origin; fix the Vercel variable and redeploy.
- **Chat returns `dependency_unavailable` (503)** — `RAG_API_URL` is wrong or the Render service is still waking up.
- **Answers fail or embeddings error** — `EMBEDDING_API_KEY` missing/expired on Render (Environment tab of `rag-api`).
- **Worker never processes jobs** — confirm `arq rag.workers.ingestion.WorkerSettings` appears in the `rag-api` logs after start and that `REDIS_URL` resolves (both services must be in the same Render region).
