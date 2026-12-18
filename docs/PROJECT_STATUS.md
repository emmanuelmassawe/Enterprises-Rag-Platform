# Hali ya Mradi — Enterprises RAG Platform

**Tarehe:** 2026-12-18 · **Hali:** LIVE production · **PR zilizounganishwa:** #1–#29 (zote CI green)

## Hukumu (verdict)

| Kipengele | Hali |
|---|---|
| **Kazi za bidhaa (MVP: kuuliza → jibu lenye marejeo, mazungumzo, watu, gharama, admin, ulinzi)** | ✅ **IMEKAMILIKA na inafanya kazi production** |
| **Ubora wa code (gates)** | ✅ **IMEKAMILIKA** —148 tests, coverage85%, mypy strict, ruff, lint-imports, pip-audit, gitleaks kila PR |
| **Ufuatiliaji (observability)** | ✅ **IMEKAMILIKA** — LangSmith (latency, gharama, tokens, guardrails, maneno), Prometheus, admin Observability, logs |
| **Ugumu wa operation (hardening) kwa kiwango cha $0** | 🟡 **Sehemu kubwa imekamilika; nafasi3 zimebaki** (hazihitaji code — zinafuata hapa chini) |
| **Staging, alerting ya kulipia, load test kubwa, Grafana/OTel** | ⬜ **IMEHIRISHWA kwa sababu ya $0** (ulikubali vikwazo hivi) |

**Jibu fupi:** Mradi **umekamilika kwa bidhaa na kwa gates za code** na uko production. Yaliyobaki ni **ugumu wa uendeshaji** (alerting, backup-restore drill, load baseline) — yote ni hatua za uendeshaji, si kazi za code, na zimeorodheshwa kwa mpango hapo chini.

---

## 1. Kilichokamilika (kwa kanda)

### Ulinzi (Security)
- Auth ya API keys + scopes (READ/ADMIN), rate limiting (Redis + memory fallback), RLS kwenye Postgres
- Guardrails: PII (flag/redact/block), injection detector, canary leak scan, output PII scan, citation validation
- Gitleaks (kila push) + pip-audit (kila CI) + secrets hazipo kwenye git (render.yaml `sync: false`)
- Red-team tests (direct/indirect injection, Base64, Swahili, hidden Unicode)

### RAG na Jibu
- Hybrid retrieval: dense + lexical **kwa wakati mmoja** (PR #25) + RRF fusion
- Answer cache ya Redis (dakika5, epoch invalidation) — **inafanya kazi ndani ya conversation** (PR #24)
- Structured output (JSON schema), thinking level `low`, timeout **10s** + fallback model kwenye timeout/5xx/429 (PR #28)
- SSE streaming + event za maendeleo (`retrieving` → **`generating`** → `streaming`) (PR #26)
- Graceful shutdown, circuit breakers (embedding/generation), audit strict (query bila audit =503)

### Watumiaji na UI
- Login imara, chat yenye mazungumzo + marejeo, **People/Access tab**, **Usage** (gharama halisi ya fedha)
- **Administration → Observability** (auto-refresh dakika30, PR #21): outcome, model, fallback, gharama
- Labels za hatua kwenye chat (EN + SW), progress ya `generating`

### Gharama (Cost)
- Usage = hesabu halisi kutoka tokens × bei ya provider (rounding6dp) — testi inathibitisha `$2.625`
- `cost_usd` kwenye kila trace ya LangSmith + root na `rag.generation` metadata
- Bei: `provider_input_price_per_million=0.75` / `provider_output=3.75` (inaweza kubadilishwa kwa env)

### Ufuatiliaji (Observability) — PR #19–#23, #27, #29
- **LangSmith** (`rag-development`, retention siku14): `rag.query` mizizi + stages zenye **muda halisi kwa stage**
  - `rag.generation` duration = **latency ya Gemini yenyewe**
  - Tokens (input/output), `cost_usd`, `model`, `fallback`, `outcome`
  - **Guardrails**: `guardrail: input|output`, `refusal_code`, **input iliyokataliwa** (maneno halisi), **`rejected_output`**, **`rag.guardrails` → Input (swali) + Output (`verdict: passed|blocked`)**
  - Maneno halisi ya swali/jibu kwenye Input/Output panels (PR #23, idhini yako)
- **Prometheus**: `rag_query_requests_total`, `rag_query_duration_seconds`, `rag_query_cache_total{result}`, `rag_generation_fallback_total`, tracing export failures
- **Logs** (structlog): `query_cache_enabled`, `query_cache_hit`, `query_cache_get_failed`, `generation_primary_failed_trying_fallback`, `langsmith_trace_queued`
- Boot crash ya LangSmith imesahihishwa (PR #20) + deploy success imethibitishwa kila mara

### Uendeshaji (Operations)
- `render.yaml` blueprint: API (Frankfurt, free), `rag-redis` KV, env auto-wired; alembic migration kila boot
- Health: `/healthz` + `/readyz` (Render health check); CI kwenye kila PR (quality+security ~2.5 dakika)
- Kila PR: ruff/format → mypy strict → lint-imports → tests → coverage ≥80% → pip-audit → gitleaks → Vercel preview → merge → Render auto-deploy → **deploy status imethibitishwa**

### Gharama ya guardrails = je, ina-hit LLM? (swali lako)
| Kizuizi | LLM inapigwa? | Gharama |
|---|---|---|
| **Input guardrails** — injection, PII block | ❌ **HAPANA kabisa** (kabla ya retrieval/generation) | **tokens=0, cost=0** — imethibitishwa na testi (`cit_002`, `sensitive_block`, trace `cost_usd==0`) |
| Redact / flag (hali za kawaida) | Ndiyo (si kizuizi — input inaruhusiwa) | Ni kweli (llm imefanya kazi) |
| **Output guardrails** — canary/PII kwenye jibu, model refusal | Ndiyo (**lazima** — haiwezi kuscan jibu lisilokuwepo) | Tokens **halisi** zilizobiwa na Google → **cost ni kweli**; kuficha = hesabu ya uongo (tulikuwa na sheria ya "truthful reporting") |
| Cache hit | ❌ Hapana | cost=0 (outcome `cached`) |

> Kwa hiyo: **kizuizi cha input = gharama sifuri** (hakuna LLM, hakuna ongezeko la cost). Kizuizi cha output linatumia LLM kwa lazima — gharama yake ni halisi na inaonekama kwa uwazi.

---

## 2. Gates za ubora (live kwenye kila PR)

| Gate | Hali |
|---|---|
| ruff check + format | ✅100 faili |
| mypy strict (1.20.2) | ✅73 source files,0 issues |
| lint-imports (contracts) | ✅2 kept |
| Tests | ✅**148** (unit + security + eval) |
| Coverage | ✅**85%** (mlinguo ≥80%) |
| pip-audit | ✅ CI |
| gitleaks | ✅ kila push + CI |
| Vercel preview | ✅ kila PR |
| Render deploy | ✅ auto + success verified kila merge |

---

## 3. Haijakamilika — wapi tuizingatie (kwa mpango)

### P0 — hatari halisi za production (zihitaji uamuzi/wewe, si code nyingi)
1. **Hakuna alerting** — hakuna anayelipwa kulijua API imeanguka (Render free=alert za deploy pekee; LangSmith free=hakuna alerts).
   - **$0:** (a) tumia barua pepe za Render za deploy failures + ukague LangSmith/logs mara kwa wiki; au (b) chagua uptime-monitor ya bure (mfano UptimeRobot) — **inahitaji akaunti yako**.
   - Niko tayari kuweka **CI/gharama budget check** au **kijenge script ya ukaguzi wa kila wiki** ukiomba.
2. **Backup restore drill (TD-004)** — Supabase inahifadhi kila siku **lakini haijajaribiwa kurudisha**.
   - **Hatua ya wewe (~1 saa):** Supabase Dashboard → Backups → jaribu restore kwenye project ya majaribio au anza upya DB ya testi; andika matokeo.
3. **Hakuna load baseline (TD-003)** — hatujui p95 ya traffic halisi.
   - **$0:** LangSmith ina `duration_ms` ya kila stage (siku14) — naweza **kukusanya na kukupatia jedwali la latencies** kila wiki; load test (k6) inahitaji target ya kujaribu.

### P1 — ukaguzi wa ubora (niko tayari kufanya)
4. **Staging = hakuna (TD-002)** — kila kitu kwenda production moja kwa moja; kinga = CI + preview + tests. *Imekubaliwa kwa $0* — ipo kwenye "accepted tradeoffs".
5. **Browser E2E (TD-007)** — hakuna Playwright. **Naweza kuikujenga** (smoke: login → chat → citations → admin).
6. **Image scan/SBOM (TD-008)** — pip-audit ipo; picha bado hazina scanner (huhitaji CI time zaidi au tools za bure).
7. **OTel/Grafana** — imeahirishwa (ulikubali $0).

### P2 — kufunga daftari
8. Sasisha `docs/PRODUCTION_READINESS.md` + `docs/TECH_DEBT.md` na ushahidi wa PR #6–#29 (sehemu nyingi za M-stages ni za zamani).
9. Leseni ya repo (TD-014), idempotency cleanup (TD-013), OCR ya picha, documents za Kiswahili (ingekuwa na ubora wa embeddings).

---

## 4. Mpango wa ukamilishaji (mpangilio unaopendekezwa)

| # | Hatua | Mhusika | Muda |
|---|---|---|---|
| 1 | Backup restore drill + andika RTO/RPO | Wewe (nitasaidia hatua kwa hatua) | ~1 saa |
| 2 | Chagua mfumo wa alert ($0): Render emails + wiki-aguzi, AU uptime monitor bure | Wewe (chagua) | dakika15 |
| 3 | Nikukusanyie latencies kutoka LangSmith (p50/p95 kwa stage) | Mimi | ~wiki1 |
| 4 | E2E smoke test (Playwright) + kuiongeza CI | Mimi | PR1 |
| 5 | Kusasisha TECH_DEBT/PRODUCTION_READINESS na ushahidi wa sasa | Mimi | PR1 |
| 6 | Load test fupi (k6) dhidi ya endpoint ya majaribio | Pamoja | baada ya2–3 |

---

## 5. Maamuzi yaliyokubaliwa kwa makusudi (accepted tradeoffs)

- **Vifaa vya $0 pekee** — hakuna Render Starter, LangSmith Plus, Datadog, Grafana paid
- **Hakuna staging** — CI + preview + tests ndiyo kinga
- **PII iliyokataliwa na input guardrail inaenda LangSmith** (project yako, siku14) — uliomba; audit DB bina `[REDACTED]`
- **`rejected_output` iko LangSmith pekee** — API/audit hawajui text iliyozuiliwa
- **Prompt cache: hakuna** — hakuna haja (answer cache ipo); Gemini ina implicit caching yake
- **OTel/Grafana:** imeahirishwa

---

## 6. Kiwango cha ukamilishaji

```
Bidhaa (MVP feature-complete)        ██████████████ 100%  ✅ production
Code quality gates                  ██████████████ 100%  ✅ kila PR
Observability (trace/metrics/logs)  ██████████████ 100%  ✅ LangSmith+Prometheus+UI
Security baseline                   ████████████░░ ~90%  ✅ pia: E2E, image scan (P1)
Operational hardening ($0)          ████████░░░░░░ ~60%  🟡 alerts, restore drill, load baseline
Staging / paid tooling              ░░░░░░░░░░░░░░  n/a  ⬜ imeahirishwa ($0)
```

**Jumla: ~85% — bidhaa na code zimekamilika; kinachobaki ni ugumu wa uendeshaji na hatua chache za ubora (P0–P1 hapo juu).**
