from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from google.genai import errors as genai_errors

from rag.adapters.generation import gemini
from rag.adapters.generation.gemini import GeminiAnswerGenerator, GenerationProviderUnavailable


class _Models:
    def __init__(self, text: str) -> None:
        self.text = text
        self.kwargs: dict[str, object] = {}

    async def generate_content(self, **kwargs: object) -> SimpleNamespace:
        self.kwargs = kwargs
        return SimpleNamespace(
            text=self.text,
            usage_metadata=SimpleNamespace(prompt_token_count=24, candidates_token_count=9),
            candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
        )


class _Aio:
    def __init__(self, models: _Models) -> None:
        self.models = models
        self.closed = False

    async def aclose(self) -> None:
        self.closed = True


class _Client:
    def __init__(self, models: _Models) -> None:
        self.aio = _Aio(models)


@pytest.mark.asyncio
async def test_gemini_adapter_uses_schema_no_tools_and_returns_usage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    models = _Models(
        json.dumps(
            {
                "claims": [{"text": "Supported claim.", "chunk_ids": ["chunk-1"]}],
                "refusal_code": None,
            }
        )
    )
    client = _Client(models)
    monkeypatch.setattr(gemini.genai, "Client", lambda **kwargs: client)
    generator = GeminiAnswerGenerator("test-key", "gemini-3.8-flash", 5, 256, 2)

    result = await generator.generate("system", "user")

    assert result.claims[0].chunk_ids == ("chunk-1",)
    assert result.input_tokens == 24 and result.output_tokens == 9
    assert result.finish_reason == "stop"
    config = models.kwargs["config"]
    assert config.response_schema is not None
    assert not models.kwargs.get("tools")
    await generator.close()
    assert client.aio.closed


@pytest.mark.asyncio
async def test_gemini_adapter_rejects_invalid_structured_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _Client(_Models("not-json"))
    monkeypatch.setattr(gemini.genai, "Client", lambda **kwargs: client)
    generator = GeminiAnswerGenerator("test-key", "model", 5, 256, 1)

    with pytest.raises(GenerationProviderUnavailable, match="did not match schema"):
        await generator.generate("system", "user")


def _unavailable_error() -> genai_errors.ServerError:
    return genai_errors.ServerError(
        503,
        {"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}},
        None,
    )


@pytest.mark.asyncio
async def test_gemini_adapter_falls_back_after_server_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FlakyModels(_Models):
        def __init__(self, text: str) -> None:
            super().__init__(text)
            self.calls = 0

        async def generate_content(self, **kwargs: object) -> SimpleNamespace:
            self.calls += 1
            if self.calls == 1:
                raise _unavailable_error()
            return await super().generate_content(**kwargs)

    models = _FlakyModels(
        json.dumps(
            {
                "claims": [{"text": "Supported claim.", "chunk_ids": ["chunk-1"]}],
                "refusal_code": None,
            }
        )
    )
    client = _Client(models)
    monkeypatch.setattr(gemini.genai, "Client", lambda **kwargs: client)
    generator = GeminiAnswerGenerator(
        "test-key", "gemini-3.8-flash", 5, 256, 2, "gemini-3.5-flash-lite"
    )

    result = await generator.generate("system", "user")

    assert models.calls == 2
    assert models.kwargs["model"] == "gemini-3.5-flash-lite"
    assert result.claims[0].chunk_ids == ("chunk-1",)
    await generator.close()


@pytest.mark.asyncio
async def test_gemini_adapter_wraps_server_error_without_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _FailingModels(_Models):
        async def generate_content(self, **kwargs: object) -> SimpleNamespace:
            raise _unavailable_error()

    models = _FailingModels("")
    client = _Client(models)
    monkeypatch.setattr(gemini.genai, "Client", lambda **kwargs: client)
    generator = GeminiAnswerGenerator("test-key", "model", 5, 256, 1)

    with pytest.raises(GenerationProviderUnavailable, match="generation provider unavailable"):
        await generator.generate("system", "user")


class ReadTimeout(Exception):
    """Mirrors httpx.ReadTimeout, which the SDK surfaces without converting."""


@pytest.mark.asyncio
async def test_gemini_adapter_falls_back_after_read_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _HangingModels(_Models):
        def __init__(self, text: str) -> None:
            super().__init__(text)
            self.calls = 0

        async def generate_content(self, **kwargs: object) -> SimpleNamespace:
            self.calls += 1
            if self.calls == 1:
                raise ReadTimeout("read timed out")
            return await super().generate_content(**kwargs)

    models = _HangingModels(
        json.dumps(
            {
                "claims": [{"text": "Supported claim.", "chunk_ids": ["chunk-1"]}],
                "refusal_code": None,
            }
        )
    )
    client = _Client(models)
    monkeypatch.setattr(gemini.genai, "Client", lambda **kwargs: client)
    generator = GeminiAnswerGenerator(
        "test-key", "gemini-3.8-flash", 5, 256, 2, "gemini-3.5-flash-lite"
    )

    result = await generator.generate("system", "user")

    assert models.calls == 2
    assert models.kwargs["model"] == "gemini-3.5-flash-lite"
    assert result.fallback_used is True
    assert result.model == "gemini-3.5-flash-lite"
    await generator.close()


@pytest.mark.asyncio
async def test_gemini_adapter_does_not_fallback_on_client_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _BadModels(_Models):
        def __init__(self) -> None:
            super().__init__("")
            self.calls = 0

        async def generate_content(self, **kwargs: object) -> SimpleNamespace:
            self.calls += 1
            raise genai_errors.ClientError(
                400, {"error": {"code": 400, "message": "bad request", "status": "INVALID"}}
            )

    models = _BadModels()
    client = _Client(models)
    monkeypatch.setattr(gemini.genai, "Client", lambda **kwargs: client)
    generator = GeminiAnswerGenerator(
        "test-key", "gemini-3.8-flash", 5, 256, 2, "gemini-3.5-flash-lite"
    )

    with pytest.raises(GenerationProviderUnavailable, match="generation provider unavailable"):
        await generator.generate("system", "user")

    assert models.calls == 1
    await generator.close()
