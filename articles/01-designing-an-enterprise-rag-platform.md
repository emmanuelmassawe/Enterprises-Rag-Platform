# Designing an Enterprise RAG Platform: From Business Requirements to System Architecture

*Engineering Enterprise AI Systems — A 10-Part Technical Series, Part 1*

---

Every enterprise AI project I have seen start with the same question: "Can we ask questions about our own documents?" — and the same failure mode: a demo that works on one laptop with one PDF, then collapses the moment real requirements arrive. Multi-tenancy, citations, permissions, audit trails, cost ceilings. This article is about the system I built to answer that question properly: an Enterprise Hybrid RAG & LLMOps Gateway, designed from business requirements down to a deployable architecture, and now running in production on a $0 budget.

Repository: [github.com/emmanuelmassawe/Enterprises-Rag-Platform](https://github.com/emmanuelmassawe/Enterprises-Rag-Platform)

## The business problem

The target users are organizations whose employees need grounded answers from private knowledge bases — HR handbooks, policy documents, operating procedures — without sending that content to a public chatbot. The product is a multi-tenant gateway: each tenant brings their documents, each tenant's data stays isolated, and every answer carries citations back to the source. The operator (me) needs the whole platform to run at zero cost until a customer explicitly pays for more.

That last constraint is not a footnote. It shaped the architecture.

## Requirements

**Functional:** private PDF ingestion with progress; hybrid question answering with citations; conversation history; SSE streaming; feedback capture; role-gated administration (quarantine review, API keys, usage, observability); English and Swahili UI.

**Non-functional:** hard tenant isolation (a security requirement, not a nicety); auditable outcomes for every query; bounded cost and latency per request; graceful degradation when a dependency fails; and an initial infrastructure budget of exactly $0.

## High-level design

```mermaid
flowchart LR
  Browser[Browser] --> Next[Next.js BFF - Google OIDC]
  Next -->|server-held API key| API[FastAPI gateway]
  API --> PG[(PostgreSQL + pgvector + RLS)]
  API --> Redis[(Redis: state + cache)]
  API --> Blob[(Private blob store)]
  API --> Worker[ARQ ingestion worker]
  Worker --> PG
  Worker --> Gemini[Gemini embeddings + generation]
  API --> Gemini
  API --> Obs[Logs, metrics, opt-in traces]
```

Four planes: a **web plane** (Next.js BFF behind Google OIDC), an **API plane** (FastAPI), a **data plane** (PostgreSQL with row-level security, split Redis, private blob storage), and an **observability plane** (structured logs, Prometheus metrics, redacted OTel, opt-in LangSmith). Ingestion runs as a background worker on ARQ; on Render's free tier the worker shares the API container — a deliberate compromise I will come back to.

## Low-level design

The API follows a hexagonal layout enforced by import-linter contracts in CI: `api` (transport), `domain` (types and ports), `services` (use cases), `adapters` (PostgreSQL, Redis, Gemini, tracing). Configuration is validated Pydantic settings — an invalid configuration fails at startup, not at the third request.

**End-to-end query lifecycle:** authenticate (hashed API key or BFF identity) → input guardrails (injection detection, PII policy) → tenant-epoch cache lookup → hybrid retrieval (dense + full-text, reciprocal rank fusion) → context assembly under a token budget → structured generation (JSON schema: claims, citations, refusal codes) → citation validation against retrieved chunks → persist audit row → emit metrics/trace → stream progress events over SSE. Input-guardrail rejections never reach the LLM; that invariant is test-locked.

## Technology selection — and what I rejected

| Choice | Alternative I rejected | Why |
|---|---|---|
| PostgreSQL + pgvector | Pinecone / Weaviate | One operational surface, RLS for tenancy, transactions with metadata — a separate vector DB would have split the source of truth. |
| FastAPI | Django / Flask | Native async for concurrent retrieval + generation; typed schemas match the OpenAPI contract. |
| Redis (split: state + cache) | In-process cache | State (`noeviction`) for queue, rate limits, epochs; evictable cache for answer payloads. Losing cache is a miss; losing state is an outage — so they are separated. |
| Gemini structured output | Free-form text + regex parsing | Schema-validated claims make citation checking deterministic instead of probabilistic. |
| Next.js BFF | Direct browser→API | Secrets stay server-side; the browser never holds an API key. |

## Scalability, reliability, and trade-offs

Bounded everything: upload size, pages, queue depth, generation concurrency (8), token budgets, rate limits (60 req/min with an in-process fallback when Redis is down). Provider failures map to typed errors; transient failures (429/5xx/timeout) fail over once to a lighter model rather than pinning the user.

The honest trade-offs: a **single database** as both transactional store and search index limits independent scaling of retrieval — acceptable at this stage, and preferable to operating a second system. **Progress-only streaming** (no token streaming) keeps the SSE contract honest without partial-token UI complexity. The **merged worker container** is a free-tier constraint, documented as a paid-tier migration path. And the **generation timeout** was raised from 10s to 25s in production after real telemetry showed typical generation needs ~9–10s — speed will come from provider tuning, never from degrading answer quality (`keep_quality`).

## Where it stands

Live on Render (Frankfurt) + Vercel with CI gating every merge: 156 tests at 85% coverage, strict typing, hexagonal import contracts, Playwright end-to-end tests, Trivy container scanning with a fixable-CVE gate, secret scanning, and — since a pre-production security review — permission-revocation tests that run against real PostgreSQL and Redis inside CI. Known limits are documented, not hidden: no per-user collection ACLs (tenancy is collection-scoped within a tenant), load tests are harness-ready but unmeasured against staging, and Grafana Cloud / paid alerting remain deliberate $0-tier deferrals.

## Lessons learned

1. **Architecture is requirement compression** — the $0 constraint and hard isolation requirement eliminated entire categories of options before I drew a single box.
2. **The database you already operate is an architecture** — pgvector + RLS replaced three moving parts with zero.
3. **Telemetry beats intuition**: the 10s timeout that "felt right" was cutting half of all generations in production.

**Discussion question for engineers:** when you design RAG systems, do you treat the vector store as the source of truth — or the transactional database? I would love to hear where you landed and what it cost you.

---

### LinkedIn promotional post

> I built a multi-tenant enterprise RAG platform from business requirements to production — on a $0 budget.
>
> Part 1 of my engineering series breaks down the architecture: why PostgreSQL + pgvector beat a dedicated vector database, how hexagonal boundaries are enforced by CI, and what real production telemetry changed about my design (spoiler: a timeout).
>
> Full article + repository link below.

### Hashtags

#AIEngineering #RAG #SystemDesign #LLMOps #SoftwareArchitecture

### Cover image concept

A clean, dark-toned isometric diagram of the four planes (web / API / data / observability) as stacked layers, with a single highlighted request path cutting through them; small "0$" badge in the corner. No stock robot imagery — diagram-first, like the article.
