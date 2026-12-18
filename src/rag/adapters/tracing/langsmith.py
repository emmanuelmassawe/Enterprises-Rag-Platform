"""Bounded asynchronous LangSmith run exporter (metadata + question/answer text)."""

from __future__ import annotations

import asyncio
import secrets
import uuid
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, cast

import structlog
from langsmith import Client
from prometheus_client import Counter

from rag.domain.ports.tracing import LLMTracer

EXPORT_FAILURES = Counter(
    "rag_tracing_export_failures_total", "LangSmith runs dropped or failed during export"
)

_STAGE_SPECS: tuple[tuple[str, str, str], ...] = (
    ("guardrails", "chain", "guardrails_ms"),
    ("retrieval", "retriever", "retrieval_ms"),
    ("generation", "llm", "generation_ms"),
    ("citation_verification", "parser", "citation_ms"),
)


def _refusal_stage(outcome: str, code: str) -> str:
    """Map a refusal reason to the stage run that owns it (empty = root only)."""
    if outcome == "blocked":
        return "guardrails"
    if code == "insufficient_evidence":
        return "retrieval"
    if code == "citation_validation_failed":
        return "citation_verification"
    if code in {"policy_refusal", "output_scan_blocked"}:
        return "generation"
    return ""


def _root_io(metadata: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Root run content: the question asked and the answer (or rejection) given."""
    inputs: dict[str, Any] = {}
    if "question" in metadata:
        inputs["question"] = metadata["question"]
    outputs: dict[str, Any] = {}
    for key in ("answer", "refusal_code", "rejected_output"):
        if key in metadata:
            outputs[key] = metadata[key]
    return inputs, outputs


def _stage_io(stage: str, metadata: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Stage content: guardrails show the checked input and its verdict."""
    inputs: dict[str, Any] = {}
    outputs: dict[str, Any] = {}
    if stage in {"guardrails", "generation"} and "question" in metadata:
        inputs["question"] = metadata["question"]
    if stage == "generation" and "answer" in metadata:
        outputs["answer"] = metadata["answer"]
    if stage == "guardrails":
        outputs["verdict"] = "blocked" if metadata.get("outcome") == "blocked" else "passed"
    if stage in {"guardrails", "generation"} and "rejected_output" in metadata:
        outputs["rejected_output"] = metadata["rejected_output"]
    return inputs, outputs


def _stage_details(stage: str, metadata: dict[str, Any]) -> dict[str, Any]:
    """Stage-specific content-free metadata (tokens, cost, guardrail reason)."""
    details: dict[str, Any] = {}
    if stage == "generation":
        details.update(
            {
                key: metadata[key]
                for key in (
                    "model",
                    "prompt_version",
                    "input_tokens",
                    "output_tokens",
                    "finish_reason",
                    "cost_usd",
                )
                if key in metadata
            }
        )
        details["fallback"] = bool(metadata.get("fallback", False))
    elif stage == "retrieval":
        details.update(
            {
                key: metadata[key]
                for key in ("retrieved_chunks", "embedding_model")
                if key in metadata
            }
        )
    elif stage == "guardrails" and "input_pii_action" in metadata:
        details["input_pii_action"] = metadata["input_pii_action"]
    code = metadata.get("refusal_code")
    if code is not None and _refusal_stage(str(metadata.get("outcome", "")), str(code)) == stage:
        details["refusal_code"] = code
        guardrail = metadata.get("guardrail")
        if guardrail is not None:
            details["guardrail"] = guardrail
    return details


class LangSmithTracer(LLMTracer):
    """Export bounded metadata from a worker queue; raw prompts and outputs are excluded."""

    def __init__(
        self,
        api_key: str,
        project: str,
        endpoint: str | None = None,
        sample_rate: float = 1.0,
    ) -> None:
        self._client = Client(
            api_key=api_key,
            api_url=endpoint,
            hide_inputs=False,
            hide_outputs=False,
            hide_metadata=False,
            auto_batch_tracing=True,
            timeout_ms=1_000,
        )
        self._project = project
        self._sample_rate = sample_rate
        self._queue: asyncio.Queue[dict[str, str | int | float | bool]] = asyncio.Queue(512)
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        """Start the export worker when an event loop is running.

        The composition root imports synchronously (before uvicorn's loop
        exists), so a call without a loop is deferred to the first
        record_run, which always happens inside a request.
        """
        if self._task is not None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._task = loop.create_task(self._run(), name="langsmith-trace-export")

    def record_run(self, metadata: dict[str, str | int | float | bool]) -> None:
        if self._task is None:
            self.start()
        safe_metadata = {
            key: value
            for key, value in metadata.items()
            if key
            in {
                "request_id",
                "trace_id",
                "environment",
                "release",
                "model",
                "embedding_model",
                "prompt_version",
                "input_tokens",
                "output_tokens",
                "duration_ms",
                "outcome",
                "tenant_ref",
                "finish_reason",
                "fallback",
                "cost_usd",
                "input_pii_action",
                "refusal_code",
                "guardrail",
                "guardrails_ms",
                "retrieval_ms",
                "generation_ms",
                "citation_ms",
                "retrieved_chunks",
                "collection_refs",
                "question",
                "answer",
                "rejected_output",
            }
        }
        if secrets.randbelow(1_000_000) >= int(self._sample_rate * 1_000_000):
            return
        try:
            self._queue.put_nowait(safe_metadata)
            trace_ref = str(
                safe_metadata.get("trace_id", safe_metadata.get("request_id", "unknown"))
            )
            run_id = uuid.uuid5(
                uuid.NAMESPACE_URL,
                f"enterprise-rag:{trace_ref}",
            )
            structlog.get_logger("tracing").info(
                "langsmith_trace_queued",
                request_id=safe_metadata.get("request_id", "unknown"),
                langsmith_run_id=str(run_id),
            )
        except asyncio.QueueFull:
            EXPORT_FAILURES.inc()
            structlog.get_logger("tracing").warning("langsmith_export_queue_full")

    async def _run(self) -> None:
        while True:
            metadata = await self._queue.get()
            try:
                await asyncio.to_thread(self._export, metadata)
            except Exception:
                EXPORT_FAILURES.inc()
                structlog.get_logger("tracing").warning("langsmith_export_failed")
            finally:
                self._queue.task_done()

    def _export(self, metadata: dict[str, Any]) -> None:
        now = datetime.now(UTC)
        start_time = now - timedelta(milliseconds=int(metadata.get("duration_ms", 0)))
        request_ref = str(metadata.get("trace_id", metadata.get("request_id", "unknown")))
        root_id = uuid.uuid5(uuid.NAMESPACE_URL, f"enterprise-rag:{request_ref}")
        root_keys = (
            "request_id",
            "trace_id",
            "tenant_ref",
            "environment",
            "release",
            "outcome",
            "collection_refs",
            "duration_ms",
            "input_tokens",
            "output_tokens",
            "cost_usd",
            "model",
            "fallback",
            "input_pii_action",
            "refusal_code",
            "guardrail",
        )
        root_inputs, root_outputs = _root_io(metadata)
        self._client.create_run(
            id=root_id,
            name="rag.query",
            run_type="chain",
            inputs=root_inputs,
            outputs=root_outputs,
            project_name=self._project,
            start_time=start_time,
            end_time=now,
            extra={"metadata": {key: metadata[key] for key in root_keys if key in metadata}},
        )
        cursor = start_time
        for stage, run_type, stage_ms_key in _STAGE_SPECS:
            stage_ms = metadata.get(stage_ms_key)
            if stage_ms is None:
                continue
            stage_end = cursor + timedelta(milliseconds=int(stage_ms))
            stage_metadata: dict[str, Any] = {
                "stage": stage,
                "environment": metadata["environment"],
                "release": metadata["release"],
                "tenant_ref": metadata["tenant_ref"],
                "duration_ms": int(stage_ms),
            }
            stage_metadata.update(_stage_details(stage, metadata))
            stage_inputs, stage_outputs = _stage_io(stage, metadata)
            self._client.create_run(
                id=uuid.uuid5(root_id, stage),
                parent_run_id=root_id,
                name=f"rag.{stage}",
                run_type=cast(
                    Literal["tool", "chain", "llm", "retriever", "embedding", "prompt", "parser"],
                    run_type,
                ),
                inputs=stage_inputs,
                outputs=stage_outputs,
                project_name=self._project,
                start_time=cursor,
                end_time=stage_end,
                extra={"metadata": stage_metadata},
            )
            cursor = stage_end

    async def close(self, timeout_seconds: float = 0.25) -> None:
        task = self._task
        if task is None:
            return
        try:
            await asyncio.wait_for(self._queue.join(), timeout=timeout_seconds)
        except TimeoutError:
            EXPORT_FAILURES.inc(self._queue.qsize())
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        self._task = None
        try:
            await asyncio.wait_for(asyncio.to_thread(self._client.flush), timeout=1.25)
        except Exception:
            EXPORT_FAILURES.inc()
            structlog.get_logger("tracing").warning("langsmith_flush_failed")
