"""Locust load test for the RAG API — reports TTFB and full-stream latency.

Run from the repository root:

    pip install "locust>=2.31,<3"
    export RAG_API_KEY="rag...."   # bootstrap key from the identity directory
    locust -f loadtest/locustfile.py                  # UI at http://localhost:8089
    locust -f loadtest/locustfile.py --headless -u 5 -t 2m

Two rows appear in the statistics table:

* ``POST /v1/query (TTFB)``      — time until response headers arrive (server responsiveness).
* ``POST /v1/query (full stream)`` — time until the SSE answer finishes (perceived latency).

``RAG_HOST`` overrides the target host (default: the Render API). The first
request after Render's free-tier cold start takes ~50 s; the warm-up request
below wakes the instance and is intentionally not recorded.
"""

from __future__ import annotations

import itertools
import logging
import os
import time

import requests
from locust import HttpUser, between, task

logger = logging.getLogger(__name__)

API_KEY = os.environ.get("RAG_API_KEY", "")
DEFAULT_HOST = os.environ.get("RAG_HOST", "https://rag-api-591q.onrender.com")
REQUEST_TIMEOUT = 90  # seconds; the BFF allows 60 s per query
QUESTIONS = itertools.cycle(
    [
        "What are our current onboarding steps?",
        "Summarize the latest policy update.",
        "Which documents are included in the compliance collection?",
        "What does the employee handbook say about remote work?",
        "Give me a short summary of the quality assurance process.",
    ]
)


class RagApiUser(HttpUser):
    """Virtual user: wakes the service, resolves a collection, then queries."""

    host = DEFAULT_HOST
    wait_time = between(1.5, 4.0)

    def on_start(self) -> None:
        self.collection_id: str | None = None
        base = (self.environment.host or DEFAULT_HOST).rstrip("/")
        # Cold-start warm-up, kept out of the statistics on purpose.
        try:
            requests.get(f"{base}/healthz", timeout=60)
        except requests.RequestException as exc:
            logger.warning("warm-up request failed: %s", exc)
        if not API_KEY:
            logger.error("RAG_API_KEY is not set; query tasks will report failures")
            return
        headers = {"Authorization": f"Bearer {API_KEY}"}
        try:
            response = requests.get(
                f"{base}/v1/collections?limit=1", headers=headers, timeout=REQUEST_TIMEOUT
            )
            response.raise_for_status()
            items = response.json().get("items") or []
            if items:
                self.collection_id = items[0]["id"]
            else:
                logger.error("no collections available for the load test")
        except (requests.RequestException, ValueError, KeyError) as exc:
            logger.error("collection setup failed: %s", exc)

    @task(5)
    def query_stream(self) -> None:
        """POST /v1/query (stream=true): records TTFB, then fires full-stream latency."""
        if not API_KEY or not self.collection_id:
            self.environment.events.request.fire(
                request_type="POST",
                name="POST /v1/query (skipped: setup failed)",
                response_time=0,
                response_length=0,
                exception=RuntimeError("RAG_API_KEY or collection missing"),
            )
            return
        payload = {
            "question": next(QUESTIONS),
            "collection_ids": [self.collection_id],
            "stream": True,
        }
        started = time.perf_counter()
        response = self.client.post(
            "/v1/query",
            json=payload,
            name="POST /v1/query (TTFB)",
            headers={"accept": "text/event-stream"},
            stream=True,
            timeout=REQUEST_TIMEOUT,
        )
        # The TTFB row is recorded by Locust as soon as headers arrive.
        if response.status_code != 200:
            return
        stream_failed: Exception | None = None
        try:
            for line in response.iter_lines(decode_unicode=True):
                if line and line.startswith("event: error"):
                    stream_failed = AssertionError("SSE error event received")
                    break
        except requests.RequestException as exc:
            stream_failed = exc
        self.environment.events.request.fire(
            request_type="POST",
            name="POST /v1/query (full stream)",
            response_time=(time.perf_counter() - started) * 1000,
            response_length=0,
            exception=stream_failed,
            context={},
        )

    @task(1)
    def health(self) -> None:
        """Light readiness probe mixed into the traffic."""
        self.client.get("/readyz")
