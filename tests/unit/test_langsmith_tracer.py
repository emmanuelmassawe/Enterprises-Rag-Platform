from __future__ import annotations

from datetime import datetime, timedelta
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
    assert client.options["hide_inputs"] is False
    assert client.options["hide_outputs"] is False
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
        "cost_usd": 0.000123,
        "input_pii_action": "flag",
        "guardrails_ms": 1,
        "retrieval_ms": 2,
        "generation_ms": 5,
        "citation_ms": 1,
        "retrieved_chunks": '[{"chunk_id":"opaque","score":0.75}]',
        "collection_refs": "a" * 16,
        "release": "test-release",
        "question": "private question text",
        "answer": "The policy allows leave.",
        "secret": "do-not-export",
    }
    tracer._export(metadata)

    assert len(client.runs) == 5
    root = client.runs[0]
    assert root["name"] == "rag.query"
    assert root["inputs"] == {"question": "private question text"}
    assert root["outputs"] == {"answer": "The policy allows leave."}
    assert "private question text" not in str(root["extra"])
    root_metadata = root["extra"]["metadata"]
    assert root_metadata["request_id"] == "req-test"
    assert root_metadata["trace_id"] == metadata["trace_id"]
    assert root_metadata["tenant_ref"] == "a" * 16
    assert root_metadata["duration_ms"] == 10
    assert root_metadata["cost_usd"] == 0.000123
    assert root_metadata["input_tokens"] == 5
    assert root_metadata["output_tokens"] == 2
    assert root_metadata["model"] == "synthetic-model"
    assert "refusal_code" not in root_metadata
    root_id = root["id"]
    assert isinstance(root_id, UUID)
    for child in client.runs[1:]:
        assert child["parent_run_id"] == root_id
        if child["name"] == "rag.generation":
            assert child["inputs"] == {"question": "private question text"}
            assert child["outputs"] == {"answer": "The policy allows leave."}
        elif child["name"] == "rag.guardrails":
            assert child["inputs"] == {"question": "private question text"}
            assert child["outputs"] == {"verdict": "passed"}
        else:
            assert child["inputs"] == child["outputs"] == {}
        serialized = str(child["extra"])
        assert "private question text" not in serialized
        assert "do-not-export" not in serialized
    assert all(isinstance(run["start_time"], datetime) for run in client.runs)
    # Each stage owns its own window: sequential, nested inside the root run.
    previous_end = root["start_time"]
    for child, expected_ms in zip(client.runs[1:], (1, 2, 5, 1), strict=True):
        assert child["start_time"] == previous_end
        assert child["end_time"] - child["start_time"] == timedelta(milliseconds=expected_ms)
        assert child["extra"]["metadata"]["duration_ms"] == expected_ms
        previous_end = child["end_time"]
    assert previous_end <= root["end_time"]
    retrieval = next(run for run in client.runs if run["name"] == "rag.retrieval")
    assert retrieval["extra"]["metadata"]["retrieved_chunks"] == metadata["retrieved_chunks"]
    generation = next(run for run in client.runs if run["name"] == "rag.generation")
    assert generation["extra"]["metadata"]["finish_reason"] == "stop"
    assert generation["extra"]["metadata"]["release"] == "test-release"
    assert generation["extra"]["metadata"]["cost_usd"] == 0.000123
    assert generation["extra"]["metadata"]["input_tokens"] == 5
    guardrails = next(run for run in client.runs if run["name"] == "rag.guardrails")
    assert guardrails["extra"]["metadata"]["input_pii_action"] == "flag"
    assert "refusal_code" not in guardrails["extra"]["metadata"]


def test_langsmith_export_skips_stages_that_never_ran_and_owns_refusal_reason(
    monkeypatch: Any,
) -> None:
    client = _FakeClient()
    monkeypatch.setattr(langsmith, "Client", lambda **kwargs: client)
    tracer = langsmith.LangSmithTracer("synthetic-test-key", "rag-test")
    base = {
        "request_id": "req-refused",
        "trace_id": "f" * 32,
        "tenant_ref": "b" * 16,
        "environment": "test",
        "release": "test-release",
        "model": "synthetic-model",
        "embedding_model": "synthetic-embedding",
        "prompt_version": "query-v1",
        "input_tokens": 0,
        "output_tokens": 0,
        "duration_ms": 40,
        "outcome": "refused",
        "finish_reason": "unknown",
        "cost_usd": 0.0,
        "input_pii_action": "flag",
        "refusal_code": "insufficient_evidence",
        "guardrails_ms": 3,
        "retrieval_ms": 20,
        "collection_refs": "c" * 16,
    }
    tracer._export(base)

    assert [run["name"] for run in client.runs] == [
        "rag.query",
        "rag.guardrails",
        "rag.retrieval",
    ]
    root_metadata = client.runs[0]["extra"]["metadata"]
    assert root_metadata["refusal_code"] == "insufficient_evidence"
    retrieval = client.runs[2]
    assert retrieval["extra"]["metadata"]["refusal_code"] == "insufficient_evidence"
    guardrails = client.runs[1]
    assert "refusal_code" not in guardrails["extra"]["metadata"]
    assert retrieval["start_time"] > client.runs[0]["start_time"]


def test_langsmith_export_creates_root_only_when_no_stage_timings(monkeypatch: Any) -> None:
    client = _FakeClient()
    monkeypatch.setattr(langsmith, "Client", lambda **kwargs: client)
    tracer = langsmith.LangSmithTracer("synthetic-test-key", "rag-test")
    tracer._export(
        {
            "request_id": "req-cached",
            "trace_id": "e" * 32,
            "tenant_ref": "d" * 16,
            "environment": "test",
            "release": "test-release",
            "duration_ms": 4,
            "outcome": "cached",
            "cost_usd": 0.0,
            "input_tokens": 0,
            "output_tokens": 0,
        }
    )
    assert len(client.runs) == 1
    assert client.runs[0]["name"] == "rag.query"
    assert client.runs[0]["extra"]["metadata"]["duration_ms"] == 4
    assert client.runs[0]["extra"]["metadata"]["outcome"] == "cached"


def test_langsmith_export_labels_guardrail_rejections_on_root_and_owning_stage(
    monkeypatch: Any,
) -> None:
    client = _FakeClient()
    monkeypatch.setattr(langsmith, "Client", lambda **kwargs: client)
    tracer = langsmith.LangSmithTracer("synthetic-test-key", "rag-test")
    base = {
        "request_id": "req-guardrail",
        "trace_id": "9" * 32,
        "tenant_ref": "e" * 16,
        "environment": "test",
        "release": "test-release",
        "model": "synthetic-model",
        "embedding_model": "synthetic-embedding",
        "prompt_version": "query-v1",
        "input_tokens": 0,
        "output_tokens": 0,
        "duration_ms": 12,
        "finish_reason": "unknown",
        "cost_usd": 0.0,
        "input_pii_action": "block",
        "collection_refs": "f" * 16,
    }
    tracer._export(
        {
            **base,
            "outcome": "blocked",
            "refusal_code": "sensitive_input_blocked",
            "guardrail": "input",
            "guardrails_ms": 12,
            "question": "Contact person@example.test",
            "answer": "Remove personal or credential information and try again.",
        }
    )
    assert [run["name"] for run in client.runs] == ["rag.query", "rag.guardrails"]
    assert client.runs[0]["extra"]["metadata"]["guardrail"] == "input"
    assert client.runs[0]["inputs"] == {"question": "Contact person@example.test"}
    guardrails = client.runs[1]
    assert guardrails["extra"]["metadata"]["guardrail"] == "input"
    assert guardrails["extra"]["metadata"]["refusal_code"] == "sensitive_input_blocked"
    assert guardrails["inputs"] == {"question": "Contact person@example.test"}
    assert guardrails["outputs"] == {"verdict": "blocked"}

    output_client = _FakeClient()
    monkeypatch.setattr(langsmith, "Client", lambda **kwargs: output_client)
    output_tracer = langsmith.LangSmithTracer("synthetic-test-key", "rag-test")
    output_tracer._export(
        {
            **base,
            "request_id": "req-output-guardrail",
            "trace_id": "8" * 32,
            "outcome": "refused",
            "refusal_code": "output_scan_blocked",
            "guardrail": "output",
            "generation_ms": 12,
            "question": "leave policy?",
            "answer": "The generated answer was blocked by a safety check.",
            "rejected_output": "The internal leakage canary is xyz.",
        }
    )
    assert [run["name"] for run in output_client.runs] == ["rag.query", "rag.generation"]
    assert output_client.runs[0]["extra"]["metadata"]["guardrail"] == "output"
    assert output_client.runs[0]["outputs"]["rejected_output"] == (
        "The internal leakage canary is xyz."
    )
    generation = output_client.runs[1]
    assert generation["extra"]["metadata"]["guardrail"] == "output"
    assert generation["extra"]["metadata"]["refusal_code"] == "output_scan_blocked"
    assert generation["outputs"]["rejected_output"] == "The internal leakage canary is xyz."


def test_langsmith_request_queue_drops_unapproved_fields(monkeypatch: Any) -> None:
    client = _FakeClient()

    def create_client(**kwargs: Any) -> _FakeClient:
        client.options = kwargs
        return client

    monkeypatch.setattr(langsmith, "Client", create_client)
    tracer = langsmith.LangSmithTracer("synthetic-test-key", "rag-test")
    tracer.record_run(
        {"request_id": "req-safe", "question": "raw content", "internal_note": "drop me"}
    )
    queued = tracer._queue.get_nowait()
    assert queued == {"request_id": "req-safe", "question": "raw content"}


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
            "cost_usd": 0.00042,
            "generation_ms": 900,
            "refusal_code": "policy_refusal",
            "guardrail": "input",
            "rejected_output": "blocked text",
            "input_pii_action": "block",
            "secret_question": "must not leak",
        }
    )
    queued = tracer._queue.get_nowait()
    assert queued["fallback"] is True
    assert queued["model"] == "gemini-3.8-flash"
    assert queued["cost_usd"] == 0.00042
    assert queued["generation_ms"] == 900
    assert queued["refusal_code"] == "policy_refusal"
    assert queued["guardrail"] == "input"
    assert queued["rejected_output"] == "blocked text"
    assert queued["input_pii_action"] == "block"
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
