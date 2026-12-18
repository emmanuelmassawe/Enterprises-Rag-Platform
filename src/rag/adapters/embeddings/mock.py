"""Deterministic mock embeddings for the browser E2E suite ($0, offline).

Vectors are a signed bag-of-words projection: every token contributes to a
stable bucket, so texts that share words land close together and retrieval
behaves realistically without calling the paid embedding API. The word
`MOCK_LLM=1` selects this adapter in composition and in the ARQ worker.
"""

from __future__ import annotations

import hashlib
import math
import re


class MockEmbeddings:
    """Deterministic, normalized bag-of-words vectors (no network)."""

    _tokens = re.compile(r"[a-z0-9]+")

    def __init__(self, dimensions: int = 128) -> None:
        if dimensions < 8:
            raise ValueError("mock embedding dimensions must be at least 8")
        self.dimensions = dimensions
        self.model = "mock-embedding"

    async def embed(self, contents: list[str]) -> list[list[float]]:
        if not contents:
            return []
        if len(contents) > 100:
            raise ValueError("embedding batch exceeds 100 chunks")
        return [self._vector(text) for text in contents]

    async def close(self) -> None:
        return None

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for token in self._tokens.findall(text.lower()):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            vector[index] += 1.0 if digest[4] % 2 == 0 else -1.0
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0.0:
            vector[0] = 1.0
            return vector
        return [value / norm for value in vector]
