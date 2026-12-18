# LLMOps in Practice: Observability and Reliability Engineering for Enterprise RAG

*Engineering Enterprise AI Systems — A 10-Part Technical Series, Part 8*

---

You cannot run an AI system in production on logs you read only when something breaks. Traditional backends fail loudly (500s); LLM systems fail *quietly* — a fallback that looks like an answer, a latency drift that averages into the noise, a spend that triples over a weekend. This article covers the observability and reliability stack of my Enterprise Hybrid RAG & LLMOps Gateway: what is instrumented, how alerting works at $0, and which SLOs are honest.

Repository: [github.com/emmanuelmassawe/Enterprises-Rag-Platform](https://github.com/emmanuelmassawe/Enterprises-Rag-Platform)

## Why AI systems need specialised observability

Three failure classes that standard APM misses:

1. **Quality drift without errors** — answers stay200 OK while grounding degrades.
2. **Provider-shaped failures** — 429s, model timeouts, silent fallbacks to a lighter model.
3. **Cost as a metric** — tokens are the real resource; requests are not.

My instrumentation answers four questions per query: *Was it answered? By which model (primary or fallback)? How long did each phase take? What did it cost?*

## The stack: three planes at $0

```
Application
 ├─ structlog JSON logs  ──────────────► Render log stream (ops)
 ├─ Prometheus metrics (/metrics, Bearer-gated) ► scraped in-cluster
 ├─ OTel spans (redacted attributes) ──► Alloy ► local Prometheus + Grafana (dev profile)
 └─ LangSmith tracing (opt-in) ────────► Q/A content visible for debugging
Audit DB: every outcome as a row (outcome, model, tokens, latency) ► Admin → Observability
```

Key decisions:

- **Traces are redacted by construction.** Span attributes carry latency, outcome, model, token counts — not prompt content. The audit DB keeps query text for authorized admins (with PII policy applied); telemetry never becomes a second copy of sensitive data. LangSmith is **opt-in** with a known trade-off: Q/A content goes to the provider for debugging (the user-visible choice), while metadata stays content-free.
- **Metrics are Bearer-gated** — an open `/metrics` on a public URL is an info leak and a free DoS target.
- **One honest dashboard:** Admin → Observability shows totals, retrieval vs generation percentiles, outcomes (answered/unavailable/fallback/cached/refused/blocked), and spend — the numbers from this article all come from there.

## SLIs and SLOs — what I enforce, what I propose

| Signal | SLI | SLO / target | Enforcement |
|---|---|---|---|
| Availability | 2xx on `/readyz` probes | ≥ 99.5% (design goal) | 10-minute GitHub health probe → issue alert (proposed SLO automation is open work) |
| Latency | p50 / p95 end-to-end | ≤ 10 s / ≤ 12 s | Tracked per query; alerting not yet automated |
| Answer integrity | outcome distribution | Fallback rate trending down | Tracked; no automated threshold yet |
| Cost | spend per period | Free-tier budget ($0 infra) | Tracked per query |

Stating the gaps is deliberate: **proposed SLOs that nothing enforces are wishes.** Availability alerting is live (probe → issue → auto-close on recovery, verified end-to-end when a cold-start false alarm — caused by my own 45 s timeout beating Render's ~50 s wake — was diagnosed and the alert closed itself on a warm 200); latency and fallback SLOs are measured but unalerted.

## Retrieval and provider monitoring

- **Retrieval:** hybrid search is instrumented as its own latency phase (visible in the dashboard split), plus outcome counts for empty-evidence refusals.
- **Provider health:** fallback events are first-class metrics — 22 fallbacks in the first window told the real story (provider capacity), not a bug in my code. Primary/fallback model ids are recorded per query, so quality comparisons later are possible without archaeology.
- **Token consumption:** per-query token usage × configured pricing = per-query spend; the first window averaged ~$0.001/query.

## Alerting and incident response at $0

No PagerDuty, no Datadog. The chain: **scheduled probe → GitHub issue (labelled `production-alert`) → Watch→Issues email notification → on recovery, the same workflow auto-closes the issue.** It has fired once in anger (the cold-start false alarm), been root-caused, and the fix (10-minute cadence to stay inside Render's 15-minute sleep threshold, 90-second timeout sized against documented cold starts) is merged. Free-tier monitoring with real teeth — and a documented upgrade path if the stakes grow.

## Observability cost trade-offs

| Option | Cost | Why not (yet) |
|---|---|---|
| Local Prometheus + Grafana (dev profile) | $0 | Runs where I already run; dashboards I own. |
| Grafana Cloud / Datadog | Paid tiers | Out of scope under the $0 constraint until the owner opts in. |
| Full-content OTel to a vendor | Paid + compliance surface | Redacted local spans cover engineering needs today. |
| LangSmith | Free tier, opt-in | Content leaves the boundary — an explicit, documented choice. |

## Lessons learned

1. **Instrument outcomes, not just errors** — fallbacks, refusals and cache hits are the health of a RAG system.
2. **Redact at the source** — scrubbing telemetry later never works; the pipeline must be born clean.
3. **Alerting you have actually tested once** is worth three dashboards you have never opened.

**Discussion question:** for your LLM services — which signal would you alert on first: fallback rate, p95 latency, or answer-integrity metrics? And is it actually wired to a human today?

---

### LinkedIn promotional post

> LLM systems fail quietly: 200 OK while quality drifts, fallbacks wearing the costume of success.
>
> Part 8 of my engineering series: LLMOps for enterprise RAG — structlog + Bearer-gated Prometheus + redacted OTel + opt-in LangSmith, an Admin dashboard that made every number in this series auditable, and $0 alerting that has actually fired (cold-start false alarm), been root-caused, and auto-closed itself on recovery.
>
> Full article below — including the SLOs I measure but do not yet enforce.

### Hashtags

#LLMOps #Observability #SRE #RAG #AIOps

### Cover image concept

Three horizontal telemetry lanes (logs, metrics, traces) flowing into a single dashboard card showing p50/p95/fallbacks/spend, with a small GitHub-issue alert badge lighting up and turning green again.
