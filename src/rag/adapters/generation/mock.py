"""Deterministic mock answer generator for the browser E2E suite ($0, offline).

Cites the real `chunk_id=...` markers found in the evidence prompt so the
production citation-validation path runs unchanged. With no evidence it
returns an empty claim list, which the service turns into the normal
`insufficient_evidence` refusal. The word `MOCK_LLM=1` selects this adapter.
"""

from __future__ import annotations

import re

from rag.domain.ports.query import GeneratedClaim, GenerationResult

_CHUNK_ID = re.compile(r"chunk_id=([0-9a-fA-F-]{36})")
_ANSWER = "The handbook states employees are entitled to 20 days of paid leave per year."


class MockAnswerGenerator:
    """Return a fixed, citation-bearing claim without calling any provider."""

    def __init__(self, model: str = "mock-generation") -> None:
        self.model = model

    async def generate(self, system_instruction: str, user_content: str) -> GenerationResult:
        chunk_ids = list(dict.fromkeys(_CHUNK_ID.findall(user_content)))
        if not chunk_ids:
            return GenerationResult(
                claims=(),
                refusal_code=None,
                input_tokens=8,
                output_tokens=4,
                finish_reason="stop",
                model=self.model,
                fallback_used=False,
            )
        return GenerationResult(
            claims=(GeneratedClaim(_ANSWER, tuple(chunk_ids)),),
            refusal_code=None,
            input_tokens=32,
            output_tokens=24,
            finish_reason="stop",
            model=self.model,
            fallback_used=False,
        )

    async def close(self) -> None:
        return None
