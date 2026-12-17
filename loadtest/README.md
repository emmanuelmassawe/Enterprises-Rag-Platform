# Latency load test (Locust)

Measures API latency percentiles (p50/p95/p99) and requests-per-second against
the deployed RAG API with the open-source [Locust](https://locust.io) tool.
Runs on your laptop — no paid services involved.

## Setup

```bash
pip install "locust>=2.31,<3"
export RAG_API_KEY="rag...."   # bootstrap key from the identity directory
```

## Run (web UI — recommended)

```bash
locust -f loadtest/locustfile.py
```

Open <http://localhost:8089>, keep the pre-filled host
(`https://rag-api-591q.onrender.com`), set **Number of users** (start with 5),
**Spawn rate** 1–2/s, press **Start**.

## Run (headless)

```bash
locust -f loadtest/locustfile.py --headless -u 5 -t 2m
```

## What the numbers mean

| Statistics row | Meaning |
| --- | --- |
| `POST /v1/query (TTFB)` | Time until response headers arrive — server responsiveness. |
| `POST /v1/query (full stream)` | Time until the SSE answer finishes — **perceived answer latency**. |
| `GET /readyz` | Light readiness probe mixed into the traffic. |

Watch the **95%** and **99%** columns on the `full stream` row: that is the
latency most users experience.

## Notes

- The first request after Render's free-tier cold start takes ~50 s. The
  warm-up request in `locustfile.py` wakes the instance and is not recorded.
- Render free tier runs a single instance, so throughput saturates at roughly
  `users ÷ average latency`; failures appear if concurrency exceeds it.
- Override the target with `RAG_HOST=...` or the `--host` flag.
- The load test talks to the FastAPI backend directly with the Bearer key;
  the Vercel BFF is not part of this path.
