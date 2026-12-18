import { defineConfig } from "@playwright/test";

// Browser E2E for the full stack: FastAPI (MOCK_LLM=1) + ARQ worker + Next.js.
// PostgreSQL and Redis must already be reachable through DATABASE_URL and
// REDIS_URL (CI services, or a local `docker run`), and scripts/e2e_seed.py
// must have been evaluated into the environment so WEB_IDENTITY_DIRECTORY_JSON
// exists. Browsers are installed once with `npx playwright install chromium`.
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 15_000 },
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    locale: "en-GB",
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command:
        "cd .. && uv run uvicorn rag.composition:app --host 127.0.0.1 --port 8000 --no-server-header",
      url: "http://127.0.0.1:8000/healthz",
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    },
    {
      command: "cd .. && uv run arq rag.workers.ingestion.WorkerSettings",
      port: 9000,
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    },
    {
      // Plain `next dev` binds localhost only: the package script pins
      // --hostname 0.0.0.0 for containers, and NextAuth would then derive
      // redirect URLs from 0.0.0.0, splitting the session cookie's host.
      command: "npx next dev",
      url: "http://localhost:3000/en/login",
      reuseExistingServer: !process.env.CI,
      timeout: 180_000,
    },
  ],
});