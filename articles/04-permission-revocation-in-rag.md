# Permission Revocation in Enterprise RAG: Preventing Stale Retrieval and Cached Data Leakage

*Engineering Enterprise AI Systems — A 10-Part Technical Series, Part 4*

---

The security review question that changed my architecture: *"What happens to an answer about a document the moment access to it is revoked?"* If your RAG system keeps serving the old answer from cache, you do not have a permission system — you have a permission delay. This article is the engineering story of revocation in my Enterprise Hybrid RAG & LLMOps Gateway: stale indexes, cache leakage, tenant epochs, and the CI tests that now prove revocation works against real infrastructure.

Repository: [github.com/emmanuelmassawe/Enterprises-Rag-Platform](https://github.com/emmanuelmassawe/Enterprises-Rag-Platform)

## The problem: permissions move faster than indexes

Documents are ingested once but permissions change continuously: an HR policy is reclassified, a contract is put under legal hold, a collection is closed to part of the organization. Three staleness surfaces appear:

1. **Index metadata** — a chunk still marked eligible after its document was withdrawn.
2. **Answer cache** — a previously computed answer that re-uses now-forbidden chunks.
3. **Async jobs** — an in-flight ingestion re-inserting a quarantined document.

Tenant isolation (Part 3) solves none of these: the requester is *allowed* — the *document* is not.

## Design decision: PostgreSQL as the retrieval source of truth

Hybrid retrieval always queries PostgreSQL live — pgvector and `tsvector` are read at query time under the eligibility predicate (`status='ready'`, not quarantined, clearance approved, tenant scope). There is no external search index to fall out of sync, because there is no second copy of the truth. The dangerous word in RAG architecture is *replica*; I chose not to have one.

## Quarantine lifecycle

Revocation = **quarantine** the document (soft state, auditable, reversible on appeal) rather than hard delete. Quarantine flips the eligibility predicate, and subsequent retrieval cannot return its chunks. Hard deletion remains available; quarantine is the operational default because enterprise revocations are frequently temporary and always need an audit trail.

## The answer cache: the real vulnerability

The cache keyed by (question, collections, top_k, filters, prompt version) can outlive permissions by design — caches are *supposed* to outlive re-computation. Two mechanisms close the gap:

1. **Tenant epochs.** Each tenant carries a version number in Redis; any permission event (quarantine, collection change) bumps it. The cache key embeds the epoch, so a revocation invalidates every cached answer for that tenant atomically — O(1), no key scanning, no wildcard deletes.
2. **Serve-time revalidation.** Even a cache hit re-validates that its cited chunks still pass the eligibility predicate before the answer is returned. The cache becomes a performance layer, never an authority.

**Race conditions:** a revocation concurrent with an in-flight generation may complete the answer — but it is written under the *old* epoch, so it can never be *served* after the bump. The guarantee is monotonic: once a revocation commits, no later read observes pre-revocation content. What I do not claim: stopping an answer that was already being streamed to the client when revocation landed — that window exists in every system I know and is bounded by request duration, not cache duration.

## Proof: revocation tests against real PostgreSQL and Redis

Unit tests mock infrastructure; revocation bugs live in infrastructure. So CI runs integration tests with **real PostgreSQL 17 and Redis 8.2** (GitHub Actions services):

| Test | What it proves |
|---|---|
| `test_revoked_content_disappears_on_the_next_question` | Seed → question answered with citation → **cache hit proven** → quarantine + epoch bump → same question again → `insufficient_evidence`, and the provider is *never consulted*. |
| `test_foreign_tenant_collection_scope_yields_nothing` | Cross-tenant scope returns nothing even when rows physically exist. |
| Service-level unit test | Cache bypass + refusal path without infrastructure. |

One hard-won detail: seeds must set `status='ready'` explicitly — the retrieval predicate filters on it, and a test that "passes" because the seed forgot it is a false green. I found exactly that failure in CI and fixed the seed rather than the assertion.

**Measured results:** both integration tests green in CI (real PG + Redis); the full suite is **156 tests at 85% coverage**. Cache invalidation latency is not separately instrumented — the epoch bump is a single Redis write inside the revocation call path (sub-millisecond operation), but I will not publish a percentile I have not collected.

## Accepted trade-offs and limitations

- **Per-user collection ACLs are absent** (tenancy is collection-scoped) — revocation granularity today is document/collection, not user×document.
- **Epoch invalidation is tenant-wide:** a single revocation drops *all* cached answers for that tenant. Correctness over hit-rate — tenants can warm the cache again in minutes.
- **No cross-region revocation lag analysis** — single-region deployment makes this moot today.
- **Queue-level revocation:** an in-flight ingestion job for a quarantined document completes and is then filtered at read time; the alternative (job cancellation) adds complexity for zero read-path gain.

## Lessons learned

1. **Caches are permission systems unless you design them otherwise** — embed authorization state in the key or revalidate at serve time; ideally both.
2. **Prove security with infrastructure tests** — the bug class only exists where the real database and the real cache are.
3. **Prefer revocable state (quarantine) with epochs over destructive deletes** — enterprises need reversibility and audits.

**Discussion question:** how does *your* system handle the moment between "permission revoked" and "next read"? Is your cache keyed by authorization state, or are you hoping nobody notices the window?

---

### LinkedIn promotional post

> A cached answer outliving a permission is not a performance bug — it is a data breach with a TTL.
>
> Part 4 of my engineering series: permission revocation in an enterprise RAG system. PostgreSQL as the single retrieval truth, quarantine lifecycles, tenant-epoch cache invalidation, and CI tests that prove — against real PostgreSQL and Redis — that a revoked document's answer does not survive the next question.
>
> Full article below, including the failure I found while writing the tests.

### Hashtags

#DistributedSystems #RAG #DataSecurity #PostgreSQL #AIEngineering

### Cover image concept

A sequence diagram style visual: a document card turning from green "allowed" to red "quarantined", with a cache block dissolving behind it and an arrow to a fresh "insufficient evidence" response; monospace timeline ticks along the bottom.
