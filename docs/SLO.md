# Service Level Objectives

The numeric targets below were proposed at M9 (2026-11-17), confirm with owner. **Update (2026-12-18):** production measurement now exists — Admin → Observability records end-to-end and per-stage (retrieval/generation) percentiles over live traffic; the first production window showed p50 ≈ 5.9 s and p95 ≈ 23.3 s before the 25 s timeout fix, against the revised interactive target of **p50 ≤ 10 s, p95 ≤ 12 s**. Rows keep their M9 wording where unchanged; the first-token row is superseded by the progress-only SSE contract.

| SLI | Proposed objective | Measurement | Alert response |
|---|---|---|---|
| API availability | 99.5% monthly, excluding planned maintenance | Successful `/healthz` synthetic checks plus request success counts | **Live:** 10-minute GitHub health probe opens/updates a `production-alert` issue (Watch→Issues email) and auto-closes on recovery — chain verified end-to-end in production. |
| Non-LLM request latency | p95 <=300 ms at agreed baseline | `rag_http_request_duration_seconds` grouped by bounded route template | Ticket when p95 exceeds objective for 15 minutes. |
| Full answer latency | p50 <=10 s and p95 <=12 s for typical queries, excluding provider outages (revised from a single p95 <=10 s after real generation times proved longer) | Request histogram with query-stage metrics; stage percentiles live in Admin → Observability | Tracked per query; automated latency alerting not yet wired (open item). |
| Query first-token latency | **Superseded** — the API uses a progress-only SSE contract (no token stream) | First progress event ≈0.4 s; the complete answer arrives as one terminal event | Historical M9 target retained for context only; interactive latency is governed by the full-answer p50/p95 row above. |
| Ingestion reliability | No lost accepted jobs; failures end in retry or failed job state | `rag_ingestion_jobs_total`, Redis queue and DB job status | Ticket on oldest queued age / DLQ threshold after baseline. |
| Security canary | Zero tolerated leaks | `rag_ai_canary_leaks_total` | Immediate page; disable generation and follow AI incident runbook. |
| Trace export | No user request waits for LangSmith | `rag_tracing_export_failures_total` and queue behavior | Ticket on sustained export failures; trace outages do not fail query requests. |

The local `observability` Compose profile exposes Prometheus on `127.0.0.1:9090` and Grafana on `127.0.0.1:3000`. Alloy scrapes API and worker metrics every 15 seconds and accepts OTLP HTTP traces on the private Compose network. The local profile is for development only. Production contact points, silences, synthetic canaries, retention and Grafana Cloud credentials are configured in deployment, not committed here.

## Baseline load procedure

Provide a synthetic tenant, collection and API key to `make load-test` via `RAG_LOAD_BASE_URL`, `RAG_LOAD_API_KEY`, `RAG_LOAD_COLLECTION_ID`, `RAG_LOAD_REQUESTS` and `RAG_LOAD_CONCURRENCY`. Use staging only. Record the generated JSON summary with model version, environment, release and query mix in a private operations record. Do not put credentials or tenant identifiers in Git. No baseline was run in M5 because no staging target/owner credentials were supplied.
