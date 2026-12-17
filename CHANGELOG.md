# Changelog

All notable changes to this project should be recorded here. The project has not yet published a semantic version.

## [Unreleased]

### Added

- Render free-tier Blueprint (`render.yaml`) and a Render + Vercel deployment guide (`docs/DEPLOYMENT.md`).
- Settings normalization for managed-Postgres URLs (`postgres://` legacy scheme and libpq `sslmode`) so provider connection strings work with the async driver.
- Production-readiness evidence and explicit M9 no-go recommendation with unresolved gates.
- README architecture diagrams and principle/control mappings.
- Technical-debt register, contributor guidance and release notes file.

### Changed

- Dependency refresh: filelock 4.6.1 and langsmith 0.16.12 (orjson 3.13.0 removed in favour of meteorjson) to clear the pip-audit gate.
- README links now include the security, operations and readiness documents.
- Default `generation_max_output_tokens` raised from 1024 to 8192 so thinking tokens cannot exhaust the cap before structured output.

### Fixed

- Live Gemini queries against `gemini-3.8-flash`: the response schema is now bare (`temperature`, `minLength`/`maxLength`, `extra="forbid"`/`additional_properties`, and nested `minItems`/`maxItems` array bounds removed) — every one of these was rejected by the API with HTTP 400, the last as a schema-complexity "too many states" error — and thinking is pinned to `low` because default thinking overran the API deadline (504 DEADLINE_EXCEEDED after four SDK retries); provider failures are logged with their underlying cause instead of masked.
- Generation falls back to `gemini-3.5-flash-lite` when `gemini-3.8-flash` still fails with server errors (503 demand spikes) after the SDK's retries; configurable via `GENERATION_FALLBACK_MODEL`.
- Frontend closing bugs: the mobile navigation drawer now closes when a conversation or New chat is selected, and the chat collection-scope dropdown closes on outside click or Escape (previously only via its Done button).
- CSS cascade: component classes (`.icon-button`, `.primary-button`, `.field`, …) now live in `@layer components` so Tailwind utilities win — the unlayered rules were beating `lg:hidden`, showing the sidebar X and hamburger on desktop where tapping X did nothing.

### Verification notes

- M9 local suite: 115 passed; branch-aware coverage 83%.
- `alembic check` on a fresh disposable PostgreSQL schema reports an index/metadata mismatch; see [TD-001](docs/TECH_DEBT.md#technical-debt-and-release-gates).
- No staging deployment, load/soak, restore, alert, browser accessibility or production release was verified.
- Sidebar toggle: the sidebar X now collapses the sidebar at every breakpoint and the header hamburger reopens it (both were `lg:hidden` on desktop, so tapping X did nothing); the mobile drawer keeps its PR #11 close paths.
- Admin Usage now estimates provider spend from token totals using the configured Gemini Flash price schedule ($0.75 input / $3.75 output per 1M tokens by default; override with `PROVIDER_INPUT_PRICE_PER_MILLION` / `PROVIDER_OUTPUT_PRICE_PER_MILLION`).
- New People tab in Administration: admins can grant a Google account web access (each person gets their own API key, shown once), list who has access, and remove them — access revokes on their next request. The Vercel proxy resolves these identities through the API (`IDENTITY_LOOKUP_TOKEN`) in addition to the static environment directory.
- Google sign-in and the auth-context endpoint now accept People-tab grants (backend lookup) in addition to the static environment directory, so a person granted from Administration can actually log in with their Google account.
- Sign-in diagnostics: the login page now explains a rejected Google sign-in (account not approved vs temporary failure, en+sw), the identity lookup trims pasted tokens and logs its failure reason (HTTP status or unreachable Render) to Vercel Function Logs, and the backend tolerates whitespace around the lookup bearer token.
- Render Blueprint declares `IDENTITY_LOOKUP_TOKEN` (sync: false) alongside `EMBEDDING_API_KEY`, so the dashboard shows the field where the shared People-lookup secret is pasted.
- LLM observability: Administration gains an Observability tab — outcome counts (answered/refused/cached/blocked/unavailable), fallback count, p50/p95 latency, token totals with estimated spend, and the latest recorded runs (question head, outcome, latency, tokens, model, fallback flag). Query audit rows now store outcome/model/fallback, and failed requests are audited and traced as `unavailable` instead of disappearing.
- Generation tracing tells the truth: the model that actually answered (including fallback) flows into audit rows, Prometheus (`rag_generation_fallback_total`), and LangSmith stage metadata (`fallback` flag, allowlisted).
- LangSmith tracing can be enabled on Render with `LANGSMITH_TRACING=true` + `LANGSMITH_API_KEY` (Developer plan, free, content-free metadata); the Blueprint declares the key field.
