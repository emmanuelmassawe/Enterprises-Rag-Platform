# Technical debt and release gates

This is the prioritized M9 register. “Owner TBD” means a product/platform owner must assign a person before production. The severity describes release impact, not an estimate of effort.

| ID | Priority | Debt / risk | Owner | Closure evidence |
|---|---|---|---|---|
| TD-001 | Closed (2026-12-18) | SQLAlchemy metadata declares `ix_conversations_tenant_owner_key_updated` exactly as created by the web migration; CI runs `alembic check` after both migrations on the populated disposable PostgreSQL. | Backend owner | Green `alembic check` in the Quality job on every push (evidence since PR #6). |
| TD-002 | Blocker | No staging deployment, private networking, selected service plans/region, remote state, or protected identity secrets have been verified. | Platform owner TBD | Staging Terraform plan and CI deployment evidence; smoke and rollback rehearsal. |
| TD-003 | Open (progress) | No k6 load/soak/spike or saturation baseline. Progress: per-query `retrieval_ms`/`generation_ms` persist since PR #31 and Admin→Observability reports live p50/p95 per stage from real traffic. | SRE owner TBD | First baseline reading from the admin tab after a week of traffic, then a k6 report against approved targets. |
| TD-004 | Blocker | No backup restore drill or measured RTO/RPO. | Data/platform owner TBD | Restore to clean staging instance, verify data and vector indexes, record measured RTO/RPO. |
| TD-005 | High | No end-to-end fault injection for Postgres, Redis, blob, Gemini, worker interruption, duplicate jobs or partial writes. | Backend/SRE TBD | Repeatable integration evidence for each failure and documented recovery/fallback. |
| TD-006 | High | Provider model, region, retention/DPA, spend caps, budget alert and generation kill-switch exercise remain unconfirmed. | Product/security owner TBD | Written owner decisions and staging tests; no production credentials in Git. |
| TD-007 | Closed (2026-12-18, scoped) | Playwright browser E2E (credentials login + PDF ingest → grounded answer with citations) runs against the full stack in CI on every push (PR #32). axe/Lighthouse budgets were not adopted ($0 scope decision). | Web owner | Green "Browser E2E (Playwright)" job; recorded flows in the playwright-report artifact. |
| TD-008 | Closed (2026-12-18) | Trivy scans the built API image in CI with a fixable HIGH/CRITICAL gate and publishes a CycloneDX SBOM artifact (`container-security`) on every push (PR #33). | Release engineering | Green gate + SBOM artifact in the Quality job; findings (if any) surface as annotations. |
| TD-009 | Open (progress) | Grafana alert delivery and on-call ownership remain unverified (Grafana is behind the $0 rule). $0 substitute shipped: a GitHub Actions health-probe cron opens/closes a `production-alert` issue every 15 minutes (PR #31; enable email via Watch → Issues). | SRE owner TBD | Owner decision on Grafana/on-call, or accept the GitHub-issue alerting path as the production standard. |
| TD-010 | Closed (2026-12-18) | SQLAlchemy metadata and migration history agree for the conversation owner index; the CI `alembic check` gate stays in place. | Backend owner | Same green CI `alembic check` evidence as TD-001 on every push. |
| TD-011 | Medium | Port contract tests and real Redis/database adapter failure tests are incomplete. | Backend owner TBD | Shared contract suite passes against fakes and real disposable services for every port. |
| TD-012 | Medium | OpenAPI spectral/contract compatibility and Markdown/Mermaid link validation are not evidenced by this M9 run. | Developer experience TBD | CI runs Spectral, API compatibility, link checker and Mermaid render without warnings. |
| TD-013 | Closed (2026-12-18) | Issuance paths already purge expired records opportunistically; a daily ARQ cron (`cleanup_expired_idempotency`, 03:17 UTC) now bounds the table even when traffic stops (PR #33). | Backend owner | Cron registered on `WorkerSettings` with unit coverage; deletion count logged as `idempotency_records_purged`. |
| TD-014 | Medium | License has no owner decision; changelog and contributor guidance were absent before M9. | Repository owner | Select license or retain explicit proprietary/no-license status; maintain docs in releases. |
| TD-015 | Open (progress) | Traceability shipped end to end in the product (trace IDs, trace UI, stage events, stage percentiles, LangSmith spans with content per owner decision); Grafana-side validation stays open with TD-009. | Observability owner TBD | Redacted end-to-end trace exercise once an owner picks a Grafana path. |

## Known limitations

- The query path currently completes generation before emitting answer tokens; the proposed first-token SLO is at risk.
- Image-only PDF OCR is unsupported.
- RLS and migration evidence is local and synthetic; it is not a substitute for staging operational evidence.
- The product is English/Swahili UI with English-only document input per current owner decisions; model and provider behavior still require evaluation.
- No paid cloud resources or production data were used in M9.
