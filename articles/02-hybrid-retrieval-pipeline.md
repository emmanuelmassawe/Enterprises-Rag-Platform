# Beyond Vector Search: Engineering a Hybrid Retrieval Pipeline with PostgreSQL and pgvector

*Engineering Enterprise AI Systems — A 10-Part Technical Series, Part 2*

---

"Vector search will fix retrieval" is one of the most expensive beliefs in applied AI. In production on my Enterprise Hybrid RAG & LLMOps Gateway, dense retrieval alone would have failed on exact identifiers — policy codes, section numbers, employee IDs — the queries enterprises actually ask. This article explains the hybrid retrieval pipeline I engineered on PostgreSQL + pgvector: why both search modes are insufficient alone, how results are fused, and what I have and have not measured.

Repository: [github.com/emmanuelmassawe/Enterprises-Rag-Platform](https://github.com/emmanuelmassawe/Enterprises-Rag-Platform)

## The two failure modes

**Dense-only search fails on lexical precision.** Embeddings compress meaning; they blur exact strings. "HR-POL-2024-017" and "HR-POL-2024-071" are near-neighbours in embedding space. For a compliance question, near is wrong.

**Keyword-only search fails on paraphrase.** PostgreSQL full-text search matches lexical tokens. "When can I work from home?" will not match a policy that says "remote work is permitted subject to manager approval" unless the words overlap.

An enterprise retrieval layer needs both behaviours, with ranking that combines them — and it needs them inside the same transactional system that holds permissions.

## Architecture

```
Question
  ├─► dense_search:   pgvector cosine similarity (gemini-embedding-2, 768-dim)
  ├─► keyword_search: plainto_tsquery → ts_rank_cd (tsvector, GIN index)
  └─► reciprocal_rank_fusion(dense, keyword, k=60) → top_k after metadata filters
```

Both paths share one eligibility predicate — tenant, collection scope, `status='ready'`, not quarantined, clearance approved — so neither channel can leak a document the other would refuse. This is the part people miss when they bolt a vector database onto an existing stack: **filters must be identical on both paths, or fusion blends permitted with forbidden.**

## Ingestion and chunking

Uploads go to private blob storage; an idempotency key makes retried jobs safe. The ARQ worker extracts PDF text **page-aware**, then chunks at ~2,400 characters with 300 overlap — large enough for self-contained context, small enough to keep a citation pointing at a real span of text. Each chunk is embedded once (Gemini `gemini-embedding-2`, 768 dimensions, cached) and stored with `tsvector` + vector + metadata in the same row. A heuristic injection/secret detector quarantines suspicious documents before they ever enter retrieval.

## Ranking and fusion

I use **reciprocal rank fusion** (k=60) rather than score mixing: dense cosine scores and `ts_rank_cd` values live on incomparable scales, and RRF only needs ranks — stable, parameter-light, and standard. Post-fusion, results pass a **minimum similarity (0.35)** floor and metadata filters (`source`, `department`, `category`, `tags`), then the top-k context is assembled under a token budget for generation.

## What I have measured — and what I have not

I will not publish Recall@K or nDCG numbers I have not run. Honest state of evidence:

| Metric | Status |
|---|---|
| Retrieval vs generation latency split | **Instrumented and live** — Admin → Observability records percentiles for both; the 30-day production window (p50 ≈ 5.9 s end-to-end) showed generation dominating the budget, not retrieval. |
| Cache hit rate, outcomes, spend | **Measured**: 4 cached of 42 queries, $0.04 total spend. |
| Recall@K, MRR, nDCG, hybrid-vs-single-channel ablation | **Not yet measured.** An evaluation dataset design exists; the harness is open work. Claiming a hybrid lift without the ablation would be exactly the fabricated benchmark I refuse to write. |
| Retrieval correctness regression | **Tested**: integration tests run hybrid search against real PostgreSQL + Redis in CI (including the cross-tenant scope test). |

## Trade-offs I accepted

- **One database as search engine**: no independent scaling of retrieval; acceptable — and it buys transactional consistency with permissions.
- **RRF over learned rankers**: no training data, no re-ranking latency, deterministic behaviour.
- **Fixed embedding model with dimensions stored per row**: changing models becomes a migration with an `embedding_dimensions` guard, not silent garbage results.
- **Page-aware chunking over semantic chunking**: predictable, cheap, explainable citations — semantic chunking needs an evaluation loop I have not built yet.

## Lessons learned

1. **Eligibility before relevance** — fusion without shared permission filters is a data-leak primitive.
2. **Rank fusion beats score fusion** when modalities disagree on scale.
3. **Benchmarks are a feature**: the pipeline is instrumented, but the ablation harness is my next piece of work — and I would rather say that than invent a number.

**Discussion question:** for your RAG systems — do you fuse at retrieval time (RRF) or at generation time (feed both result lists to the model)? What did it cost you in latency and in evaluation clarity?

---

### LinkedIn promotional post

> Dense retrieval missed "HR-POL-2024-017". Keyword search missed "when can I work from home?".
>
> Part 2 of my engineering series: the hybrid retrieval pipeline behind my enterprise RAG platform — pgvector + PostgreSQL full-text search fused with reciprocal rank fusion, one permission filter shared by both channels, and an honest table of what I have measured versus what I have not.
>
> No invented Recall@K numbers. Full article below.

### Hashtags

#AIEngineering #RAG #PostgreSQL #InformationRetrieval #LLMOps

### Cover image concept

Two search lanes (blue "semantic" and amber "lexical") converging into a single ranked list, with a padlock icon where the shared permission filter sits; PostgreSQL elephant silhouette subtly in the background.
