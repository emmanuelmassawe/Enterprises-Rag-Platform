"""Gemini structured-output adapter for the fixed no-tool answer pipeline."""

from __future__ import annotations

import asyncio
from typing import Literal

import structlog
from google import genai
from google.genai import types
from pydantic import BaseModel, Field, ValidationError

from rag.domain.ports.query import GeneratedClaim, GenerationResult


class GenerationProviderUnavailable(RuntimeError):
    """Provider, safety filter, or structured response failed safely."""


class _Claim(BaseModel):
    # extra="forbid" is omitted on purpose: the google-genai SDK serialises
    # it into the wire schema as "additional_properties", which the Gemini
    # API rejects with HTTP 400 INVALID_ARGUMENT. String length constraints
    # are omitted too: minLength/maxLength sit outside Google's
    # structured-output schema subset (also HTTP 400). Unknown response
    # fields are ignored at parse time; claim chunk IDs are validated
    # against retrieved evidence by the query service.
    text: str
    chunk_ids: list[str] = Field(min_length=1, max_length=20)


class _StructuredAnswer(BaseModel):
    # extra="forbid" omitted for the same wire-schema reason as _Claim.
    claims: list[_Claim] = Field(max_length=20)
    refusal_code: Literal["insufficient_evidence", "policy_refusal"] | None = None


class GeminiAnswerGenerator:
    """Call Gemini asynchronously with JSON-schema output and no tools configured."""

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout_seconds: float,
        max_output_tokens: int,
        max_concurrency: int,
    ) -> None:
        self.model = model
        self._max_output_tokens = max_output_tokens
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(timeout_seconds * 1000)),
        )

    async def generate(self, system_instruction: str, user_content: str) -> GenerationResult:
        try:
            async with self._semaphore:
                response = await self._client.aio.models.generate_content(
                    model=self.model,
                    contents=user_content,
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction,
                        response_mime_type="application/json",
                        response_schema=_StructuredAnswer,
                        max_output_tokens=self._max_output_tokens,
                    ),
                )
        except Exception as exc:
            # gemini-3.8-flash rejects `temperature` with HTTP 400, so no
            # sampling parameter is sent; log the provider cause before masking.
            structlog.get_logger("generation").exception(
                "generation_provider_failed", model=self.model
            )
            raise GenerationProviderUnavailable("generation provider unavailable") from exc
        if not response.text:
            raise GenerationProviderUnavailable("generation returned no structured response")
        try:
            parsed = _StructuredAnswer.model_validate_json(response.text)
        except ValidationError as exc:
            raise GenerationProviderUnavailable("generation response did not match schema") from exc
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
        )

    async def close(self) -> None:
        await self._client.aio.aclose()
