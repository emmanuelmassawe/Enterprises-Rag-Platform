# Hali ya Mradi — Enterprises RAG Platform

**Tarehe:** 2026-12-20 · **Hali:** LIVE production · **PR zilizounganishwa:** zote hadi sasa — hakuna wazi (CI green kila moja)

## Hukumu (verdict)

| Kipengele | Hali |
|---|---|
| **Kazi za bidhaa (MVP: kuuliza → jibu lenye marejeo, mazungumzo, watu, gharama, admin, ulinzi)** | ✅ **IMEKAMILIKA na inafanya kazi production** |
| **Ubora wa code (gates)** | ✅ **IMEKAMILIKA** —148 tests, coverage85%, mypy strict, ruff, lint-imports, pip-audit, gitleaks kila PR |
| **Ufuatiliaji (observability)** | ✅ **IMEKAMILIKA** — LangSmith (latency, gharama, tokens, guardrails, maneno), Prometheus, admin Observability, logs |
| **Ugumu wa operation (hardening) kwa kiwango cha $0** | 🟡 **Sehemu kubwa imekamilika; nafasi3 zimebaki** (hazihitaji code — zinafuata hapa chini) |
| **Staging, alerting ya kulipia, load test kubwa, Grafana/OTel** | ⬜ **IMEHIRISHWA kwa sababu ya $0** (ulikubali vikwazo hivi) |

**Jibu fupi:** Mradi **umekamilika kwa bidhaa, gates za code, observability, alerting na E2E** na uko production. Yaliyobaki ni hatua mbili za uendeshaji zinazohitaji wewe (**backup-restore drill**, **kuweka Watch→Issues**) na baseline ya latency ya wiki moja — zote zimeorodheshwa hapo chini.

---

## 1. Kilichokamilika (kwa kanda)

### Ulinzi (Security)
- Auth ya API keys + scopes (READ/ADMIN), rate limiting (Redis + memory fallback), RLS kwenye Postgres
- Guardrails: PII (flag/redact/block), injection detector, canary leak scan, output PII scan, citation validation
- Gitleaks (kila push) + pip-audit (kila CI) + secrets hazipo kwenye git (render.yaml `sync: false`)
- Red-team tests (direct/indirect injection, Base64, Swahili, hidden Unicode)

### RAG na Jibu
- **Demo ya umma ya kusoma tu** (bila kuingia, PR huu): `/[locale]/demo` + BFF `/api/demo/*` (allowlist: query + collections pekee), synthetic handbook iliyoseediwa na `make demo-seed`, kikomo cha maswali **50/siku** (`DEMO_QUOTA_PER_DAY`), kill-switch `DEMO_ENABLED` (web + API), stateless (hakuna historia inayoshirikiwa kati ya wageni)
- Hybrid retrieval: dense + lexical **kwa wakati mmoja** (PR #25) + RRF fusion
- Answer cache ya Redis (dakika5, epoch invalidation) — **inafanya kazi ndani ya conversation** (PR #24)
- Structured output (JSON schema), thinking level `low`, timeout **25s production** (ilipanda kutoka 10s kwa PR #50 kutoka telemetry halisi — p95 iliyopasuka) + fallback model kwenye timeout/5xx/429 (PR #28)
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
| Tests | ✅**156** (unit + security + integration ya PG/Redis halisi + eval) |
| Coverage | ✅**85%** (mlinguo ≥80%) |
| pip-audit | ✅ CI |
| gitleaks | ✅ kila push + CI |
| Vercel preview | ✅ kila PR |
| Render deploy | ✅ auto + success verified kila merge |

---

## 3. Haijakamilika — wapi tuizingatie (kwa mpango)

### P0 — hatari halisi za production
1. **Alerting — ✅ IMEKAMILIKA (PR #31, kusasishwa #57):** `.github/workflows/health-alert.yml` hupima `/healthz` + `/readyz` ya production kila **dakika10** (PR #57 — dakika15 ziliwahi kugusa usingizi wa Render, na timeout ilirekebishwa kuwa **90s** kwa cold-start ya ~50s); ikishindwa hufungua (au kutoa comment kwenye) issue ya kudumu `production-alert`, na ukirejesha hujifunga yenyewe. **Imehakikiwa halisi:** issue #55 ilitoka kwenye ukaguzi wa18 Des na kufungwa na probe ya joto yenyewe. Render bado hutuma barua pepe za kushindwa kwa deploy.
   - **Hatua ya wewe (mara moja, dakika2):** weka repo hii kwenye **Watch → Custom → Issues** ili barua pepe za GitHub zifike kwako (alert za GitHub Actions si default).
   - *Kilichokubaliwa:* hakuna threshold alerts za metrikasi (Datadog/Grafana ni behind $0).
2. **Backup restore drill (TD-004)** — DB ya **Render Postgres** (`rag-db`) ina backup policy ya Render **lakini haijajaribiwa kurudisha**. *(bado wewe)*
   - **Hatua ya wewe (~1 saa):** Render Dashboard → `rag-db` → Backups → jaribu restore kwenye project/DB ya majaribio; andika matokeo (RTO/RPO).
3. **Load/latency baseline — ✅ IMEKAMILIKA (PR #31):** kila query sasa hurekodi `retrieval_ms` na `generation_ms` (migration `c9f5e2a71d84`), na admin → Observability inaonyesha **p50/p95 kwa stage** (retrieval, generation) pamoja na jumla — baseline inajijenga kutoka traffic halisi.
   - **Hatua ya wewe:** fungua Admin → Observability baada ya wiki1 na nipe namba za p50/p95 ili zichapishwe kwenye jedwali la baseline hapa. *Kilichokubaliwa:* hakuna load test ya k6 bado (inahitaji malighafi ya kujaribu).

### P1 — ukaguzi wa ubora
4. **Staging = hakuna (TD-002)** — kila kitu kwenda production moja kwa moja; kinga = CI + preview + tests. *Imekubaliwa kwa $0* — ipo kwenye "accepted tradeoffs".
5. **Browser E2E (TD-007)** — ✅ **IMEKAMILIKA (PR #32):** suite mbili za Playwright (login + PDF→ingest→jibu lenye citations) zinaendesha stack nzima (FastAPI `MOCK_LLM=1` + arq worker + Next.js) kwenye CI kila push — bila gharama ya LLM.
6. **Image scan/SBOM (TD-008)** — ✅ **IMEKAMILIKA (PR #33):** Trivy hupima picha ya API kwenye CI (gate ya fixable HIGH/CRITICAL) na hutolea **CycloneDX SBOM** kama artifact kila push; pip-audit + gitleaks zilikuwepo.
7. **OTel/Grafana** — imeahirishwa (ulikubali $0).

### P2 — kufunga daftari
8. Sasisha `docs/PRODUCTION_READINESS.md` + `docs/TECH_DEBT.md` na ushahidi wa PR #6–#29 (sehemu nyingi za M-stages ni za zamani).
9. Leseni ya repo (TD-014), idempotency cleanup (TD-013), OCR ya picha, documents za Kiswahili (ingekuwa na ubora wa embeddings).

---

## 4. Mpango wa ukamilishaji (mpangilio unaopendekezwa)

| # | Hatua | Hali |
|---|---|---|
| 1 | Backup restore drill + andika RTO/RPO | ⬜ Wewe (~1 saa) — hatua zipo P0 #2 |
| 2 | Alerting | ✅ **Imekamilika (PR #31)** — health-probe cron + issue alerts; wewe weka Watch→Issues |
| 3 | Latency baseline (p50/p95 kwa stage) | ✅ **Imekamilika (PR #31)** — metrics live kwenye Admin→Observability; wewe nipe namba baada ya wiki1 |
| 4 | E2E smoke test (Playwright) + CI | ✅ **Imekamilika (PR #32)** — suite za Playwright (login, SSE, citations, upload) zinaendesha kwenye CI kila push |
| 5 | Kusasisha TECH_DEBT/PRODUCTION_READINESS na ushahidi wa sasa | ✅ **Imekamilika (PR #33)** — sehemu mpya ya M10 + TD-001/007/008/010/013 zimefungwa |
| 6 | Load test fupi (k6) dhidi ya endpoint ya majaribio | ⬜ Pamoja — baada ya2–3 |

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
Operational hardening ($0)          ██████████░░░░ ~70%  🟡 restore drill, load baseline
Staging / paid tooling              ░░░░░░░░░░░░░░  n/a  ⬜ imeahirishwa ($0)
```

**Jumla: ~90% — bidhaa, code, observability, alerting, E2E, revocation tests (PG+Redis halisi kwenye CI) na supply-chain scan zimekamilika; kinachobaki ni hatua za uendeshaji zinazohitaji wewe (drill ya backup, Watch→Issues, namba za baseline) na k6 load test baada ya baseline.**
