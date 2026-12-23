"""Daily budget for the public demo tenant: metered, bounded, tenant-exact."""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from rag.api.main import create_app
from rag.core.config import Settings
from rag.domain.auth import Principal, Role, Scope
from rag.domain.ports.query import CitationRecord, QueryResultRecord
from rag.domain.ports.rate_limiter import RateLimitDecision


class _KeyApplication:
    def __init__(self, principal: Principal) -> None:
        self.principal = principal

    async def authenticate(self, token: str) -> Principal:
        del token
        return self.principal


class _RecordingLimiter:
    """Per-minute windows always pass; the day window honours ``allow``."""

    def __init__(self, allow_day_calls: int) -> None:
        self.allow_day_calls = allow_day_calls
        self.calls: list[tuple[str, str, int, int]] = []

    async def consume(
        self, tenant_id: str, key_id: str, limit: int, window_seconds: int
    ) -> RateLimitDecision:
        self.calls.append((tenant_id, key_id, limit, window_seconds))
        if window_seconds != 86_400:
            return RateLimitDecision(True, limit, limit - 1, 100)
        day_calls = sum(1 for call in self.calls if call[3] == 86_400)
        allowed = day_calls <= self.allow_day_calls
        return RateLimitDecision(allowed, limit, max(0, limit - day_calls), 4_200)


class _Query:
    def __init__(self) -> None:
        self.calls = 0

    async def answer(self, **kwargs: object) -> QueryResultRecord:
        self.calls += 1
        return QueryResultRecord(
            answer="The policy allows leave.",
            citations=(
                CitationRecord("chunk-1", "doc-1", "guide.pdf", 4, "Leave", "Annual leave."),
            ),
            refusal=None,
            input_tokens=12,
            output_tokens=7,
            estimated_cost_usd=None,
            request_id=str(kwargs["request_id"]),
        )


def _client(demo_tenant: object, limiter: _RecordingLimiter, query: _Query) -> TestClient:
    principal = Principal(demo_tenant, uuid4(), frozenset({Scope.READ}), Role.VIEWER)  # type: ignore[arg-type]
    app = create_app(
        Settings(  # type: ignore[arg-type]
            app_env="test",
            demo_enabled=True,
            demo_quota_per_day=2,
            demo_quota_tenant_id=demo_tenant,
        ),
        api_key_application=_KeyApplication(principal),
        rate_limiter=limiter,
        query_service=query,
    )
    return TestClient(app)


def _ask(client: TestClient) -> object:
    return client.post(
        "/v1/query",
        headers={"Authorization": "Bearer valid"},
        json={"question": "leave policy?", "collection_ids": [str(uuid4())]},
    )


def test_demo_queries_are_charged_to_the_daily_budget() -> None:
    demo_tenant = uuid4()
    limiter = _RecordingLimiter(allow_day_calls=2)
    query = _Query()
    with _client(demo_tenant, limiter, query) as client:
        assert _ask(client).status_code == 200  # type: ignore[union-attr]
        assert _ask(client).status_code == 200  # type: ignore[union-attr]
        denied = _ask(client)
    assert denied.status_code == 429  # type: ignore[union-attr]
    assert denied.json()["code"] == "demo_quota_exceeded"  # type: ignore[union-attr]
    assert denied.headers["Retry-After"]  # type: ignore[union-attr]
    # The budget denied before generation: the provider was never consulted.
    assert query.calls == 2
    day_windows = [call for call in limiter.calls if call[3] == 86_400]
    assert len(day_windows) == 3, "every demo query must charge the day window"


def test_non_demo_tenants_are_never_metered_daily() -> None:
    demo_tenant = uuid4()
    limiter = _RecordingLimiter(allow_day_calls=0)
    query = _Query()
    other_tenant = uuid4()
    principal = Principal(other_tenant, uuid4(), frozenset({Scope.READ}), Role.VIEWER)
    app = create_app(
        Settings(app_env="test", demo_quota_per_day=2, demo_quota_tenant_id=demo_tenant),  # type: ignore[arg-type]
        api_key_application=_KeyApplication(principal),
        rate_limiter=limiter,
        query_service=query,
    )
    with TestClient(app) as client:
        response = _ask(client)
    assert response.status_code == 200  # type: ignore[union-attr]
    assert not any(call[3] == 86_400 for call in limiter.calls)
    assert query.calls == 1


def test_zero_quota_setting_disables_demo_metering() -> None:
    demo_tenant = uuid4()
    limiter = _RecordingLimiter(allow_day_calls=0)
    query = _Query()
    principal = Principal(demo_tenant, uuid4(), frozenset({Scope.READ}), Role.VIEWER)
    app = create_app(
        Settings(  # type: ignore[arg-type]
            app_env="test",
            demo_enabled=True,
            demo_quota_per_day=0,
            demo_quota_tenant_id=demo_tenant,
        ),
        api_key_application=_KeyApplication(principal),
        rate_limiter=limiter,
        query_service=query,
    )
    with TestClient(app) as client:
        response = _ask(client)
    assert response.status_code == 200  # type: ignore[union-attr]
    assert not any(call[3] == 86_400 for call in limiter.calls)


def test_kill_switch_refuses_demo_queries_entirely() -> None:
    demo_tenant = uuid4()
    limiter = _RecordingLimiter(allow_day_calls=0)
    query = _Query()
    principal = Principal(demo_tenant, uuid4(), frozenset({Scope.READ}), Role.VIEWER)
    app = create_app(
        Settings(  # type: ignore[arg-type]
            app_env="test",
            demo_enabled=False,
            demo_quota_per_day=50,
            demo_quota_tenant_id=demo_tenant,
        ),
        api_key_application=_KeyApplication(principal),
        rate_limiter=limiter,
        query_service=query,
    )
    with TestClient(app) as client:
        response = _ask(client)
    # DEMO_ENABLED=false removes the demo instantly: refused before metering
    # and before the LLM is ever consulted.
    assert response.status_code == 404  # type: ignore[union-attr]
    assert not any(call[3] == 86_400 for call in limiter.calls)
    assert query.calls == 0
