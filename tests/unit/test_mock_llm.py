"""Mock provider adapters used by the browser E2E suite (MOCK_LLM=1)."""

from __future__ import annotations

import math

import pytest

from rag.adapters.embeddings.mock import MockEmbeddings
from rag.adapters.generation.mock import MockAnswerGenerator
from rag.core.config import Settings


@pytest.mark.asyncio
async def test_mock_embeddings_are_deterministic_normalized_and_similar() -> None:
    provider = MockEmbeddings(dimensions=64)
    first, second = await provider.embed(
        ["Leave policy: twenty days of paid leave.", "Leave policy: twenty days of paid leave."]
    )
    assert first == second
    assert len(first) == 64
    assert math.isclose(math.sqrt(sum(value * value for value in first)), 1.0, rel_tol=1e-6)

    (unrelated,) = await provider.embed(["Quantum chromodynamics lattice gauge theory"])
    (shared,) = await provider.embed(["The leave policy applies to every employee."])
    (other,) = await provider.embed(["The leave policy applies to every employee."])
    assert shared == other
    # Overlapping vocabulary must beat disjoint vocabulary for retrieval to work.
    dot = sum(a * b for a, b in zip(first, shared, strict=True))
    noise = sum(a * b for a, b in zip(unrelated, shared, strict=True))
    assert dot > noise

    assert await provider.embed([]) == []
    with pytest.raises(ValueError, match="100"):
        await provider.embed(["x"] * 101)
    await provider.close()


@pytest.mark.asyncio
async def test_mock_generator_cites_prompt_chunks_and_refuses_without_evidence() -> None:
    generator = MockAnswerGenerator()
    chunk_id = "11111111-2222-3333-4444-555555555555"
    result = await generator.generate(
        "system", f"Question (user data): x\nchunk_id={chunk_id}\npage=1\nbody"
    )
    assert result.refusal_code is None
    assert len(result.claims) == 1
    assert result.claims[0].chunk_ids == (chunk_id,)
    assert "20 days of paid leave" in result.claims[0].text
    assert result.model == "mock-generation"

    empty = await generator.generate("system", "Question (user data): no evidence here")
    assert empty.claims == ()
    await generator.close()


def test_mock_llm_is_rejected_for_staging_and_production() -> None:
    with pytest.raises(ValueError, match="MOCK_LLM"):
        Settings(app_env="production", mock_llm=True)
    with pytest.raises(ValueError, match="MOCK_LLM"):
        Settings(app_env="staging", mock_llm=True)
    assert Settings(app_env="test", mock_llm=True).mock_llm is True
