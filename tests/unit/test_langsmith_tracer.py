from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

import pytest

from rag.adapters.tracing import langsmith


class _FakeClient:
    def __init__(self, **kwargs: Any) -> None:
        self.options = kwargs
        self.runs: list[dict[str, Any]] = []

    def create_run(self, **kwargs: Any) -> None:
        self.runs.append(kwargs)

    def flush(self) -> None:
        return None


def test_langsmith_export_uses_empty_content_and_nested_allowlisted_metadata(
    monkeypatch: Any,
) -> None:
    client = _FakeClient()

    def create_client(**kwargs: Any) -> _FakeClient:
        client.options = kwargs
        return client

    monkeypatch.setattr(langsmith, "Client", create_client)
    tracer = langsmith.LangSmithTracer("synthetic-test-key", "rag-test")
    assert client.options["hide_inputs"] is True
    assert client.options["hide_outputs"] is True
    assert client.options["timeout_ms"] == 1_000

    metadata = {
        "request_id": "req-test",
        "trace_id": "0123456789abcdef0123456789abcdef",
        "tenant_ref": "a" * 16,
        "environment": "test",
        "model": "synthetic-model",
        "embedding_model": "synthetic-embedding",
        "prompt_version": "query-v1",
        "input_tokens": 5,
        "output_tokens": 2,
        "duration_ms": 10,
        "outcome": "answered",
        "finish_reason": "stop",
        "cost_estimate_available": False,
        "retrieved_chunks": '[{"chunk_id":"opaque","score":0.75}]',
        "collection_refs": "a" * 16,
        "release": "test-release",
        "question": "private question text",
        "secret": "do-not-export",
    }
    tracer._export(metadata)

    assert len(client.runs) == 5
    root = client.runs[0]
    assert root["name"] == "rag.query"
    assert root["inputs"] == root["outputs"] == {}
    root_metadata = root["extra"]["metadata"]
    assert root_metadata["request_id"] == "req-test"
    assert root_metadata["trace_id"] == metadata["trace_id"]
    assert root_metadata["tenant_ref"] == "a" * 16
    root_id = root["id"]
    assert isinstance(root_id, UUID)
    for child in client.runs[1:]:
        assert child["parent_run_id"] == root_id
        assert child["inputs"] == child["outputs"] == {}
        serialized = str(child["extra"])
        assert "private question text" not in serialized
        assert "do-not-export" not in serialized
    assert all(isinstance(run["start_time"], datetime) for run in client.runs)
    retrieval = next(run for run in client.runs if run["name"] == "rag.retrieval")
    assert retrieval["extra"]["metadata"]["retrieved_chunks"] == metadata["retrieved_chunks"]
    generation = next(run for run in client.runs if run["name"] == "rag.generation")
    assert generation["extra"]["metadata"]["finish_reason"] == "stop"
    assert generation["extra"]["metadata"]["release"] == "test-release"


def test_langsmith_request_queue_drops_unapproved_fields(monkeypatch: Any) -> None:
    client = _FakeClient()

    def create_client(**kwargs: Any) -> _FakeClient:
        client.options = kwargs
        return client

    monkeypatch.setattr(langsmith, "Client", create_client)
    tracer = langsmith.LangSmithTracer("synthetic-test-key", "rag-test")
    tracer.record_run({"request_id": "req-safe", "question": "raw content"})
    queued = tracer._queue.get_nowait()
    assert queued == {"request_id": "req-safe"}


def test_langsmith_sampling_can_disable_external_trace_export(monkeypatch: Any) -> None:
    client = _FakeClient()

    def create_client(**kwargs: Any) -> _FakeClient:
        client.options = kwargs
        return client

    monkeypatch.setattr(langsmith, "Client", create_client)
    monkeypatch.setattr(langsmith.secrets, "randbelow", lambda _: 500_000)
    tracer = langsmith.LangSmithTracer("synthetic-test-key", "rag-test", sample_rate=0.25)
    tracer.record_run({"request_id": "req-sampled-out"})
    assert tracer._queue.empty()


def test_record_run_keeps_fallback_and_drops_unlisted_keys(monkeypatch: Any) -> None:
    client = _FakeClient()

    def create_client(**kwargs: Any) -> _FakeClient:
        return client

    monkeypatch.setattr(langsmith, "Client", create_client)
    tracer = langsmith.LangSmithTracer("synthetic-test-key", "rag-test")
    tracer.record_run(
        {
            "request_id": "req-1",
            "fallback": True,
            "model": "gemini-3.8-flash",
            "secret_question": "must not leak",
        }
    )
    queued = tracer._queue.get_nowait()
    assert queued["fallback"] is True
    assert queued["model"] == "gemini-3.8-flash"
    assert "secret_question" not in queued


def test_start_defers_outside_a_running_loop_and_record_run_queues(
    monkeypatch: Any,
) -> None:
    client = _FakeClient()
    monkeypatch.setattr(langsmith, "Client", lambda **kwargs: client)
    tracer = langsmith.LangSmithTracer("synthetic-test-key", "rag-test")
    # Composition imports synchronously: start() must not raise without a loop.
    tracer.start()
    assert tracer._task is None
    tracer.record_run({"request_id": "req-defer"})
    assert tracer._queue.qsize() == 1
    assert client.runs == []


@pytest.mark.asyncio
async def test_start_creates_the_export_worker_inside_a_running_loop(
    monkeypatch: Any,
) -> None:
    client = _FakeClient()
    monkeypatch.setattr(langsmith, "Client", lambda **kwargs: client)
    tracer = langsmith.LangSmithTracer("synthetic-test-key", "rag-test")
    tracer.start()
    tracer.start()  # idempotent
    assert tracer._task is not None
    await tracer.close()
    assert tracer._task is None
