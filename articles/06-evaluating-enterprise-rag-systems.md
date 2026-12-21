# Evaluating Enterprise RAG Systems: Measuring Retrieval Quality, Answer Reliability and Cost

*Engineering Enterprise AI Systems — A 10-Part Technical Series, Part 6*

---

Unit tests can prove your code runs; they cannot prove your RAG system is *good*. This is the evaluation gap that makes LLM projects stall after the demo: nobody can say whether the last prompt change improved or degraded answers. This article covers how I evaluate — and honestly, where I have not yet closed the loop — in my Enterprise Hybrid RAG & LLMOps Gateway.

Repository: [github.com/emmanuelmassawe/Enterprises-Rag-Platform](https://github.com/emmanuelmassawe/Enterprises-Rag-Platform)

## Why traditional testing is insufficient

A pytest suite asserts deterministic behaviour: given input X, output Y. LLM systems are distributions: the same question yields different phrasings, different citation sets, different refusal decisions across runs. Testing *contracts* (schemas, permissions, refusal codes, error shapes) is necessary and cheap — I have156 such tests — but it says nothing about **answer quality**. Quality needs a dataset, metrics, and a baseline — an evaluation *harness*, not more assertions.

## The evaluation stack I am building (and what already runs)

| Layer | What it measures | Status in my repo |
|---|---|---|
| Contract & regression tests | Schemas, permissions, guardrail invariants, cache/revocation correctness | **Live in CI** (156 tests, 85% coverage, real PostgreSQL + Redis integration). |
| Red-team suite | Injection, PII, canary, jailbreak resistance | **Live in CI** (behavioural, adversarial cases). |
| Retrieval metrics (Recall@K, MRR, nDCG) | Did we fetch the right chunks? | **Harness exists, not yet baselined** — golden dataset with expected source chunk IDs plus `make eval` scoring; thresholds intentionally unset until the first reviewed baseline. |
| Generation metrics (answer relevance, faithfulness, citation accuracy) | Is the answer true to evidence? | **Harness exists, not yet baselined** — LLM-as-a-judge (Gemini) implemented in `make eval`; human calibration and numeric floors still pending. |
| Cost & latency per query | Unit economics | **Live**: spend and percentiles recorded per query in Admin → Observability ($0.04 across the first 42 production queries). |
| Human evaluation | Ground truth | **Planned**: rubric-based review of a sampled answer set — the only layer that can validate the judge. |

## Dataset design — the part nobody wants to do

An evaluation set is a small, versioned corpus plus queries with known-good evidence: policy questions with exact source pages, paraphrase pairs, adversarial queries, and deliberately unanswerable questions (to score abstention accuracy). My design rules: **hold-out queries never seen in prompt iteration**, stratified by query type, with human-verified ground truth before any metric is computed. Until that set exists, a faithfulness score is a number without a meaning.

## LLM-as-a-judge: use it, but chain it to humans

A judge model is cheap, scalable, and consistent — and confidently wrong on exactly the hard cases (subtle unsupported claims, citation pointing at the right document but wrong sentence). My policy: the judge can rank *iterating candidates*; **release decisions require human spot-checks** on a sample, and the judge itself gets calibrated against those checks. A judge without a human anchor is an untested model scoring another untested model.

## Gates: what CI actually enforces today

Every pull request: coverage floor **80%**, type-safety, architecture contracts, security scans, red-team cases, end-to-end Playwright flows. What CI does *not* yet gate: retrieval quality deltas, faithfulness scores, or answer-relevance regressions — because the quality floors are not set yet (the golden dataset and `make eval` harness exist; thresholds stay unset until an owner-approved baseline). Stating that plainly is the point of this article: **my current gates protect correctness; my quality gates are the next milestone.**

## Baselines and honest numbers

From the first production window (42 queries): p50 ≈ 5.9 s, p95 ≈ 23.3 s (pre-timeout-fix), 22 fallbacks, 4 cache hits, 5 refusals, 0 blocked, $0.04 spend. These are *operational* baselines — real, reproducible from the dashboard — not quality scores. Targets on record: p50 ≤ 10 s, p95 ≤ 12 s. For retrieval and answer quality, my baseline will be the first labelled dataset run, and I will publish it with its warts.

## Cost per query as an evaluation dimension

Quality without unit cost is half a result. The observability plane attributes spend per query (real token usage × configured model pricing) — the first window averaged about **$0.001 per query** on the free-tier profile. When I later evaluate prompt or model changes, every candidate is scored on quality *and* cost together; a +2% faithfulness at 5× cost is a business decision, not an improvement.

## Lessons learned

1. **Contract tests and quality evaluation are different instruments** — one keeps you correct, the other keeps you honest.
2. **The dataset is the product** — everything else in evaluation is mechanical once labelled ground truth exists.
3. **Refuse to publish metrics you have not computed** — my tables say "not yet measured" where others would invent a percentage.

**Discussion question:** what is your minimum viable RAG evaluation set — and who in your organisation owns the ground truth when the model and the human disagree?

---

### LinkedIn promotional post

> My CI can prove the answer is *well-formed*. It cannot yet prove the answer is *true*.
>
> Part 6 of my engineering series: evaluating enterprise RAG — why pytest is not evaluation, how I layer contract tests, red-team cases, cost/latency telemetry and (next) labelled retrieval and faithfulness metrics, and my rule that LLM-as-a-judge never ships alone: humans calibrate the judge.
>
> Full article below — including exactly which metrics I have not measured yet.

### Hashtags

#LLMEvaluation #RAG #MLOps #AIEngineering #QualityEngineering

### Cover image concept

A dashboard-style split: left side green checkmarks (contracts, security, latency), right side a deliberately empty chart frame labelled "faithfulness — dataset pending", connected by a dotted roadmap arrow.
