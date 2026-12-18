# Engineering Low-Latency RAG APIs with FastAPI, Redis and Server-Sent Events

*Engineering Enterprise AI Systems — A 10-Part Technical Series, Part 7*

---

RAG latency is not one number — it is a budget: authentication, guardrails, cache lookup, retrieval, fusion, generation, validation, and everything after. This article breaks down how my Enterprise Hybrid RAG & LLMOps Gateway spends that budget with FastAPI, Redis and Server-Sent Events — including the production incident that taught me where the real floor lives.

Repository: [github.com/emmanuelmassawe/Enterprises-Rag-Platform](https://github.com/emmanuelmassawe/Enterprises-Rag-Platform)

## The latency budget

Requirements, as engineered: interactive answers must feel conversational — target **p50 ≤ 10 s, p95 ≤ 12 s** (revised from an initial ≤ 3 s first-token aspiration after production data proved generation-dominated). Everything non-LLM was engineered for hundreds of milliseconds; the LLM owns seconds.

Measured first production window (42 queries): **p50 ≈ 5.9 s, p95 ≈ 23.3 s** — p50 comfortably inside target, p95 blown out by timeouts and provider stalls. That p95 *was* the design input for the fix below.

## Sync versus async, and where work actually happens

FastAPI's async stack matters because the request path is I/O-bound throughout: PostgreSQL, Redis, provider calls. The path avoids blocking work entirely — no sync DB drivers, no CPU-bound embedding on the event loop. Heavy lifting happens off-request:

- **Ingestion** runs on ARQ (Redis-backed queues) with bounded concurrency (8 workers), idempotency keys for safe retries, and typed job states visible to the admin UI.
- **Rate limiting** (fixed window, 60 req/min, in-process fallback when Redis is down) protects the expensive path — an unbounded AI gateway is a bill, not a service.

## Server-Sent Events without lying about streaming

The API offers SSE — but honest SSE. I chose **progress-only streaming** (`progress_only`): structured phase events (authenticating → retrieving → generating → validating) rather than token-by-token deltas. Why: token streaming would require provider streaming plumbing, partial-answer persistence semantics, and a UI contract for aborted generations — complexity with no quality gain under `keep_quality`. The first event reaches the client in **~0.4 s**, so the interface feels alive while the model works. Events are ordered, resumable-by-reconnect is out of scope (single-shot answers), and terminal events carry typed outcomes: answered, refused, unavailable.

## Caching as a latency feature

Redis holds two planes (separate instances on the free tier): **state** (`noeviction` — queues, rate limits, tenant epochs) and **cache** (evictable answer payloads, TTL 300 s). A cache hit collapses the whole generation path to retrieval + validation — the revocation-safe design (Part 4) means revalidation on every hit, which is a predicate check against PostgreSQL, still far cheaper than generation. In the first window, 4 of 42 queries were cache hits.

## Timeouts, retries, fallbacks: the p95 story

The incident: with a 10 s generation timeout, **about half of real generations were cut off** — 22 fallbacks in 42 queries, double-timeouts inflating p95 to 23.3 s. The fix was not caching tricks; it was reading the telemetry: typical generation needs ~9–10 s, so production moved to **25 s** (`GENERATION_TIMEOUT_SECONDS`, environment-specific, no code change), with one failover to a lighter model for transient 429/5xx/timeout — **one** attempt, because retry storms are how gateways become outages. `keep_quality` forbade buying latency back by shrinking context or downgrading models.

**Error handling taxonomy:** typed errors map to RFC 9457 problem responses; outcomes are truthful (unavailable ≠ answered-with-empty), recorded per query in audit and metrics — the fallback path never masquerades as success.

## Concurrency and backpressure

Bounded generation concurrency (8) on the worker; bounded queue depth with reject-on-full semantics for uploads; rate limits at the edge of the expensive path. On a free-tier single container this is the difference between *slow* and *down*: shedding load preserves latency for admitted requests.

## Performance optimization trade-offs

| Optimization | What it cost |
|---|---|
| Progress-only SSE | No token-level UX; simpler, honest contract. |
| 25 s timeout | Longer worst-case hangs on true provider stalls; fewer false failures. |
| Single-container worker | Competes with API for CPU on free tier — documented paid-tier path. |
| Cache with serve-time revalidation | A predicate query per hit — correctness over raw hit latency. |
| No response compression tuning / no HTTP/2 push | Unnecessary at current scale; revisit with load-test numbers. |

## Honest benchmark status

| Metric | Value |
|---|---|
| End-to-end p50 / p95 (30-day window, pre-fix) | **5.9 s / 23.3 s** — real, from Admin → Observability |
| Targets on record | p50 ≤ 10 s, p95 ≤ 12 s |
| First SSE event | **~0.4 s** |
| Cache hit rate | 4 / 42 queries |
| p99, throughput under concurrency, error rate under load | **Not measured** — a load-test harness exists in the repo but has never been run against staging. I will not publish a p99 I have not collected. |

## Lessons learned

1. **Read the percentile split, not the average** — p50 looked fine while p95 was on fire; the fix came from the *shape* of the distribution.
2. **Streaming is a contract decision** — progress-only bought perceived performance at honest cost.
3. **Timeouts are product decisions** — the number encodes how long you promise a human you will make them wait.

**Discussion question:** where is the line for you — progressive status events, or true token streaming? What complexity did your choice add, and what did it buy?

---

### LinkedIn promotional post

> Half of my production generations were being killed by a 10-second timeout that "felt right".
>
> Part 7 of my engineering series: the latency budget of an enterprise RAG API — FastAPI async paths, split Redis planes, honest progress-only SSE (first event in ~0.4 s), bounded concurrency, and how production telemetry moved my timeout from 10 s to 25 s without touching answer quality.
>
> p50 5.9 s. p95 23.3 s — the story of fixing it below.

### Hashtags

#FastAPI #Latency #SSE #BackendEngineering #RAG

### Cover image concept

A horizontal latency-budget bar sliced into phases (auth, guardrails, retrieval, generation, validation), with the generation slice dominating in a different colour and a small "timeout" marker cut through it.
