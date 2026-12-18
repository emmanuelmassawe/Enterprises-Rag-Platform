"""Gemini structured-output adapter for the fixed no-tool answer pipeline."""

from __future__ import annotations

import asyncio
from typing import Literal

import structlog
from google import genai
from google.genai import errors, types
from prometheus_client import Counter
from pydantic import BaseModel, ValidationError

from rag.domain.ports.query import GeneratedClaim, GenerationResult

GENERATION_FALLBACKS = Counter(
    "rag_generation_fallback_total",
    "Generation requests that retried on the fallback model",
)


class GenerationProviderUnavailable(RuntimeError):
    """Provider, safety filter, or structured response failed safely."""

    def __init__(self, message: str, *, fallback_attempted: bool = False) -> None:
        super().__init__(message)
        self.fallback_attempted = fallback_attempted


def _is_transient(exc: BaseException) -> bool:
    """Whether a provider failure is worth one fallback attempt.

    5xx responses, rate limits, timeouts, and connection failures all clear
    eventually. Transport timeouts do not surface as SDK errors - httpx raises
    ``ReadTimeout`` and aiohttp raises ``TimeoutError`` - so they are matched
    by class name and OSError instead. Other client errors would fail
    identically on the fallback model.
    """
    if isinstance(exc, errors.ServerError):
        return True
    if isinstance(exc, errors.ClientError):
        return exc.code == 429
    if isinstance(exc, OSError):  # builtin TimeoutError and ConnectionError included
        return True
    name = type(exc).__name__
    return "Timeout" in name or "Transport" in name


class _Claim(BaseModel):
    # The wire schema stays deliberately bare: extra="forbid" would serialise
    # as "additional_properties", string length constraints sit outside
    # Google's structured-output subset, and nested array bounds (maxItems on
    # claims and chunk_ids) trip the API's schema-complexity limit
    # ("too many states", HTTP 400). Unknown response fields are ignored at
    # parse time; chunk IDs are validated against retrieved evidence by the
    # query service, and the claim count is bounded by max_output_tokens.
    text: str
    chunk_ids: list[str]


class _StructuredAnswer(BaseModel):
    claims: list[_Claim]
    refusal_code: Literal["insufficient_evidence", "policy_refusal"] | None = None


class GeminiAnswerGenerator:
    """Call Gemini asynchronously with JSON-schema output, no tools, and a fallback model."""

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout_seconds: float,
        max_output_tokens: int,
        max_concurrency: int,
        fallback_model: str | None = None,
    ) -> None:
        self.model = model
        self._fallback_model = fallback_model
        self._max_output_tokens = max_output_tokens
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000)),
        )

    async def generate(self, system_instruction: str, user_content: str) -> GenerationResult:
        model_used = self.model
        fallback_used = False
        try:
            response = await self._invoke(self.model, system_instruction, user_content)
        except Exception as exc:
            # Transient failures (5xx spikes, rate limits, timeouts, resets)
            # retry once on the fallback model instead of failing the query
            # after the full timeout. Transport timeouts are not ServerError,
            # so without this gate they skipped the fallback entirely.
            if not _is_transient(exc) or self._fallback_model is None:
                self._log_failure(self.model)
                raise GenerationProviderUnavailable("generation provider unavailable") from exc
            GENERATION_FALLBACKS.inc()
            fallback_used = True
            model_used = self._fallback_model
            structlog.get_logger("generation").warning(
                "generation_primary_failed_trying_fallback",
                model=self.model,
                error=type(exc).__name__,
                code=getattr(exc, "code", None),
            )
            try:
                response = await self._invoke(
                    self._fallback_model, system_instruction, user_content
                )
            except Exception as fallback_exc:
                self._log_failure(self._fallback_model)
                raise GenerationProviderUnavailable(
                    "generation provider unavailable", fallback_attempted=True
                ) from fallback_exc
        if not response.text:
            raise GenerationProviderUnavailable(
                "generation returned no structured response", fallback_attempted=fallback_used
            )
        try:
            parsed = _StructuredAnswer.model_validate_json(response.text)
        except ValidationError as exc:
            raise GenerationProviderUnavailable(
                "generation response did not match schema", fallback_attempted=fallback_used
            ) from exc
        usage = response.usage_metadata
        candidates = getattr(response, "candidates", None) or []
        candidate = candidates[0] if candidates else None
        finish_reason = (
            getattr(candidate.finish_reason, "name", str(candidate.finish_reason)).lower()
            if candidate is not None and candidate.finish_reason is not None
            else None
        )
        return GenerationResult(
            claims=tuple(
                GeneratedClaim(claim.text, tuple(claim.chunk_ids)) for claim in parsed.claims
            ),
            refusal_code=parsed.refusal_code,
            input_tokens=usage.prompt_token_count if usage and usage.prompt_token_count else 0,
            output_tokens=usage.candidates_token_count
            if usage and usage.candidates_token_count
            else 0,
            finish_reason=finish_reason,
            model=model_used,
            fallback_used=fallback_used,
        )

    async def _invoke(
        self, model: str, system_instruction: str, user_content: str
    ) -> types.GenerateContentResponse:
        async with self._semaphore:
            return await self._client.aio.models.generate_content(
                model=model,
                contents=user_content,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    response_mime_type="application/json",
                    response_schema=_StructuredAnswer,
                    max_output_tokens=self._max_output_tokens,
                    # Default thinking on gemini-3.8-flash overruns the
                    # API deadline (504 DEADLINE_EXCEEDED even after the
                    # SDK's four retries); "low" keeps the short structured
                    # answer well inside it ("minimal" errors on 3.8).
                    thinking_config=types.ThinkingConfig(thinking_level="low"),
                ),
            )

    @staticmethod
    def _log_failure(model: str) -> None:
        # Call only from an except block so structlog captures the cause.
        structlog.get_logger("generation").exception("generation_provider_failed", model=model)

    async def close(self) -> None:
        await self._client.aio.aclose()
