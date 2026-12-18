# Building Cost-Efficient AI Infrastructure with Terraform and Infrastructure as Code

*Engineering Enterprise AI Systems — A 10-Part Technical Series, Part 9*

---

"Enterprise-grade" and "$0" are not usually found in the same sentence. Yet my Enterprise Hybrid RAG & LLMOps Gateway runs production on free tiers — while keeping the migration path to paid infrastructure written down, costed, and one owner decision away. This article is the FinOps story: how the infrastructure is provisioned, what it actually costs, what it would model-cost under growth, and which reliability compromises the free tier forces.

Repository: [github.com/emmanuelmassawe/Enterprises-Rag-Platform](https://github.com/emmanuelmassawe/Enterprises-Rag-Platform)

## Requirements before tooling

- **Reproducibility:** a fresh environment must be constructible from the repository, not from a console session.
- **Environment separation:** production, staging, local — each with isolated secrets and data.
- **Zero recurring spend** until a customer pays — an explicit product constraint, not an accident.
- **Documented upgrade path:** every free-tier compromise must say what it costs to remove.

## Deployment architecture

```
GitHub (main) ─► CI: quality gates + E2E ─► Render blueprint deploy
                └► Vercel deploy (web, preview per PR)
Terraform (staging workflow, manual trigger) ─► isolated staging stack
Secrets: platform env vars only (never in the repo — CI secret scanning enforces it)
```

- **Render blueprint (`render.yaml`)** is the production IaC: web service, PostgreSQL, Redis, private bucket, worker profile, health checks, scheduled jobs — declarative, reviewable in PRs, and the same file a paid-tier upgrade edits.
- **Vercel** hosts the Next.js BFF with preview deployments per pull request — reviewable UI changes before merge.
- **Terraform** provisions an isolated **staging** stack on demand (manual workflow trigger) — deliberately not on every push: free-tier quota does not stretch to always-on staging.
- **CI/CD:** every merge to main runs quality gates (156 tests, coverage floor, security scans) then deploys both planes; rollbacks are a re-deploy of the previous commit — simple, boring, tested by history.

## Secrets management

Secrets live in platform environment variables only; the repository contains no credentials (enforced by gitleaks on push and a secret-scan gate on PRs). Database URLs, provider keys and session secrets are injected at runtime. The `$0` discipline includes the audit trail: a leaked key would cost more in trust than in tokens.

## Cost: actual versus modelled — clearly separated

**Actual expenditure (real, from production telemetry):**

| Item | Cost (first 30-day window) |
|---|---|
| Infrastructure (Render free + Vercel free + GitHub Actions) | **$0** |
| LLM usage (42 queries, mixed primary/fallback) | **$0.04** (~$0.001/query) |
| Observability stack (local Prometheus/Grafana, self-hosted) | **$0** |

**Modelled estimates (arithmetic from real unit costs — not measurements):**

| Scenario | Model | Est. monthly |
|---|---|---|
| 1,000 queries/month | $0.001/query × 1,000 | ≈ $1 in tokens |
| 10,000 queries/month, single worker | tokens + Render Starter (~$7/mo class) | ≈ $10–20 + capacity planning |
| Paid-tier upgrade (documented in README) | Render Starter + LangSmith Plus class | tens of USD/month — **owner opt-in only** |

These are projections with visible arithmetic, not promises — and they are why the paid-upgrade section of my documentation is framed as an owner decision, never a default.

## Free-tier limitations I accepted (and their prices)

| Limitation | Consequence | Migration path |
|---|---|---|
| Render sleeps after idle | ~50 s cold starts; health-probe cadence engineered around it (10-minute probe) | Paid instance eliminates sleep |
| Single container (API + worker) | Worker competes with API for CPU | Split worker service |
| No always-on staging | Staging is on-demand | Second environment on paid tier |
| No external APM | Self-hosted telemetry only | Grafana Cloud/Datadog — owner opt-in |
| Provider rate limits | Fallbacks under burst (22 in first window) | Quota increase / paid tier |

## Scaling strategy and disaster recovery

Scaling today is vertical-by-plan, not horizontal-by-default: bounded concurrency (8 generation workers), rate limiting (60 req/min), queue backpressure — the system sheds load instead of melting. Recovery: **RTO/RPO target15 minutes**, `pg_dump`-based backup path documented in the repository, daily scheduled jobs on Render. Honest status: the backup *procedure* is written; the restore *drill* is a pending operator action — a backup nobody has restored is a hypothesis, and I document it as such.

## Lessons learned

1. **Constraints are architecture** — the $0 rule eliminated options early and forced everything into reviewable, declarative config.
2. **Separate actual spend from modelled spend** — mixing them is how engineering estimates become fiction.
3. **Write the paid migration path while you are still free** — it is the proof that free-tier compromises were choices, not dead ends.

**Discussion question:** how do you treat free-tier constraints in production systems — as blockers to avoid, or as forcing functions that expose which reliability features you actually need?

---

### LinkedIn promotional post

> Production, enterprise RAG, multi-tenant, CI-gated — and $0 infrastructure.
>
> Part 9 of my engineering series: the FinOps reality behind it — Render blueprint + Terraform staging + Vercel previews as reviewable IaC, secrets that exist only in platform env vars (enforced by scanning), actual spend of $0 infra + $0.04 in tokens for 42 queries, and clearly-labelled modelled costs for growth — plus every free-tier compromise with its migration path written down.
>
> Full article below.

### Hashtags

#FinOps #Terraform #CloudEngineering #AIInfrastructure #DevOps

### Cover image concept

A split ledger visual: left side "ACTUAL" with $0.00 entries in green, right side "MODELLED" with projected bars in neutral grey; a small cloud diagram with a padlock between them.
