# Securing Multi-Tenant RAG Systems: PostgreSQL RLS, Authentication and Tenant Isolation

*Engineering Enterprise AI Systems — A 10-Part Technical Series, Part 3*

---

Multi-tenancy is where RAG projects quietly fail security review. A working demo proves nothing: the question is not "can tenant A get an answer?" but "can tenant A *ever* obtain tenant B's data — through the API, the cache, the queue, an error message, or a race?" This article documents the security architecture of my Enterprise Hybrid RAG & LLMOps Gateway: threat model, PostgreSQL Row-Level Security, authentication paths, and the limitations I accept.

Repository: [github.com/emmanuelmassawe/Enterprises-Rag-Platform](https://github.com/emmanuelmassawe/Enterprises-Rag-Platform)

## Threat model

Assets: tenant documents, chunks, conversations, audit rows, API keys, embeddings (embeddings *are* document derivatives). Adversaries: an authenticated tenant (curious or compromised), an unauthenticated caller, and a malicious document (prompt injection, secret exfiltration). Out of scope: nation-state attackers, physical access, and a fully compromised database superuser (who can read anything by definition — my control there is auditability, not prevention).

The core risk: **cross-tenant leakage**. In a RAG system it arrives through four doors — the query API, shared caches, asynchronous jobs, and telemetry.

## PostgreSQL Row-Level Security: the structural control

All 12 tenant-owned tables have **forced RLS** with tenant policies, and composite primary keys carry `tenant_id`. Application connections run with a per-request tenant context; the database — not application discipline — enforces isolation. A forgotten `WHERE tenant_id = ?` in a future query is *still blocked* by the policy.

This is the decision I would defend hardest: **push authorization into the layer that already owns the data.** ORMs can be bypassed; RLS cannot be forgotten by an ORM bug.

The cost: schema discipline (every table needs the tenant column and policy), migration rigour (RLS is tested in integration), and no easy cross-tenant analytics — which is correct for a security boundary.

## Authentication: two paths, one identity mapping

1. **Machine tenants:** long-lived API keys, stored as SHA-256 hashes (never reversible), shown once at creation. Comparison uses constant-time primitives; lookup is by key id, then hash verification.
2. **Human users:** Google OIDC through a Next.js Backend-for-Frontend. **The browser never holds an API key or a provider credential** — the BFF exchanges the session for server-side credentials (the BFF pattern). Identity is mapped to the tenant server-side; a forged `X-Tenant-Id` header changes nothing because the tenant comes from the verified identity, not from client input.

## Rate limiting and abuse control

Redis fixed-window limits (60 req/min, with burst semantics) protect generation capacity — the expensive path. With Redis down, an in-process fallback (10 req/min) keeps the system *degraded but bounded*, because fail-open on an AI gateway means a bill.

## Prompt injection: input and output guardrails

- **Input:** an injection detector inspects inbound questions; PII policy flags, redacts or blocks by policy. **Guardrail rejections never reach the LLM** — that invariant is test-locked in CI (cost and data-exposure argument).
- **Retrieved documents are adversarial input too:** suspicious documents are quarantined at ingestion, and the generation schema forces claims with citations so a injected instruction inside a PDF has less room to act unobserved.
- **Output:** citation validation and canary/secret detection refuse answers that cannot be grounded.

## Security testing — evidence

| Control | Evidence |
|---|---|
| Tenant isolation | Integration tests against **real PostgreSQL + Redis** in CI: foreign-tenant scope yields nothing; revocation tests prove removed access disappears on the next question. |
| Secrets in history | Gitleaks on every push; a CI secret scan (TruffleHog) on pull requests; `pip-audit` on dependencies. |
| Container posture | Trivy gate with SBOM upload; 59 CVEs fixed earlier, 6 documented waivers with a 2027-01-15 review date. |
| Behavioral red team | Adversarial test suite (prompt injection, PII, canary, jailbreak personas) — PII and injection cases green in CI. |
| Key hygiene | Keys hashed, shown once, revocable; BFF session cookies `HttpOnly; SameSite=Lax`. |

## Accepted limitations — stated, not hidden

- **Collection-level, not per-user, ACLs:** within a tenant, access is collection-scoped. Fine-grained per-user document permissions are not implemented — a real requirement for some enterprises and on the register as outstanding work.
- **Redis fallback limiter** is weaker than the Redis path.
- **No formal penetration test** by an external party; my red-team suite is internal.
- **RLS does not protect against a leaked database superuser credential** — key management and audit logging are the mitigation.

## Lessons learned

1. **Isolation belongs in the database** — application-layer checks are a second line, never the first.
2. **Every shared resource is a tenant boundary** — caches, queues, traces, metrics labels.
3. **Write the threat model before the schema** — it is what tells you *which* tables need RLS before you have shipped the leak.

**Discussion question:** where do you draw the tenancy boundary in your own systems — row-level policies, schema-per-tenant, or database-per-tenant? What broke (or nearly broke) to make you choose?

---

### LinkedIn promotional post

> "Can tenant A ever get tenant B's data?" — through the API, the cache, the queue, a trace, or a race.
>
> Part 3 of my engineering series: how my enterprise RAG platform answers that with forced PostgreSQL RLS on 12 tables, hashed API keys, a Google-OIDC BFF where the browser never holds a secret, and test-locked guardrail invariants — plus the limitations I accept on purpose.
>
> Full article + threat model below.

### Hashtags

#AISecurity #MultiTenancy #PostgreSQL #AppSec #RAG

### Cover image concept

A cutaway database cylinder with row-level "fences" inside separating coloured tenant rows, a padlock on the perimeter; four small arrows (API, cache, queue, trace) bouncing off the fence.
