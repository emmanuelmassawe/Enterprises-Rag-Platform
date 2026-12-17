"""Behavior tests for web identity administration, lookup auth, and usage cost."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from rag.api.main import create_app
from rag.core.config import Settings
from rag.domain.auth import IdempotencyConflict, InvalidKeyGrant, Principal, Role, Scope
from rag.domain.ports.rate_limiter import RateLimitDecision

LOOKUP_TOKEN = f"{uuid4()}.lookup-secret-value-for-tests-0123456789"
IDEMPOTENCY_KEY = "test-idempotency-key-0123456789abcdef"


class _Keys:
    def __init__(self, principal: Principal) -> None:
        self.principal = principal
        self.issued: list[tuple[str, frozenset[Scope]]] = []
        self.revoked: list[UUID] = []
        self.raise_on_issue: Exception | None = None
        self.duplicate_email = False

    async def authenticate(self, _: str) -> Principal:
        return self.principal

    async def issue(self, actor: Principal, name: str, scopes: frozenset[Scope], _expires, _idem):
        if self.raise_on_issue is not None:
            raise self.raise_on_issue
        self.issued.append((name, scopes))
        record = type("Record", (), {"id": uuid4()})()
        return record, f"rag.{actor.tenant_id}.{record.id}.secret-for-{name}"

    async def revoke(self, _: UUID, key_id: UUID) -> bool:
        self.revoked.append(key_id)
        return True


class _Limiter:
    async def consume(self, *_: object) -> RateLimitDecision:
        return RateLimitDecision(True, 60, 59, 100)


class _Workspace:
    def __init__(self) -> None:
        self.identities: dict[str, dict[str, object]] = {}
        self.fail_create = False

    async def usage(self, _: UUID, since: datetime, until: datetime):
        return {
            "since": since.isoformat(),
            "until": until.isoformat(),
            "query_count": 6,
            "input_tokens": 7968,
            "output_tokens": 506,
            "estimated_cost_usd": None,
            "cost_note": "Provider price schedule is not configured.",
        }

    async def list_web_identities(self, _: UUID) -> list[dict[str, object]]:
        return list(self.identities.values())

    async def get_web_identity(self, _: UUID, email: str) -> dict[str, object] | None:
        return self.identities.get(email)

    async def create_web_identity(
        self, tenant_id: UUID, email: str, role: str, api_key: str, api_key_id: UUID
    ) -> dict[str, object]:
        if self.fail_create:
            raise IntegrityError("insert", {}, Exception("duplicate"))
        row = {
            "id": str(uuid4()),
            "email": email,
            "role": role,
            "api_key": api_key,
            "api_key_id": str(api_key_id),
            "created_at": datetime.now(UTC).isoformat(),
            "tenant_id": str(tenant_id),
        }
        self.identities[email] = row
        return row

    async def delete_web_identity(self, _: UUID, identity_id: UUID) -> tuple[bool, UUID | None]:
        for email, row in list(self.identities.items()):
            if row["id"] == str(identity_id):
                key_id = UUID(row["api_key_id"]) if row.get("api_key_id") else None
                del self.identities[email]
                return True, key_id
        return False, None


def _client(
    *, lookup_token: str | None = LOOKUP_TOKEN, workspace: _Workspace | None = None
) -> tuple[TestClient, Principal, _Workspace, _Keys]:
    tenant_id, key_id = uuid4(), uuid4()
    principal = Principal(
        tenant_id, key_id, frozenset({Scope.READ, Scope.WRITE, Scope.ADMIN}), Role.ADMIN
    )
    web = workspace or _Workspace()
    keys = _Keys(principal)
    app = create_app(
        Settings(app_env="test", identity_lookup_token=lookup_token),
        api_key_application=keys,
        rate_limiter=_Limiter(),
        web_repository=web,
    )
    return TestClient(app), principal, web, keys


def _auth() -> dict[str, str]:
    return {"Authorization": "Bearer synthetic-test-key"}


def test_price_schedule_defaults_match_gemini_flash_introduction() -> None:
    settings = Settings(app_env="test")

    assert settings.provider_input_price_per_million == 0.75
    assert settings.provider_output_price_per_million == 3.75
    assert settings.identity_lookup_token is None


def test_usage_endpoint_estimates_cost_from_token_totals() -> None:
    client, _, _, _ = _client()

    response = client.get("/v1/admin/usage", headers=_auth())

    assert response.status_code == 200
    body = response.json()
    expected = round((7968 * 0.75 + 506 * 3.75) / 1_000_000, 6)
    assert body["estimated_cost_usd"] == expected
    assert "$0.75 input / $3.75 output per 1M tokens" in body["cost_note"]


def test_identity_lookup_requires_configured_matching_token() -> None:
    unconfigured, _, _, _ = _client(lookup_token=None)
    assert (
        unconfigured.get(
            "/v1/web/identity?email=person@example.com",
            headers={"Authorization": "Bearer anything"},
        ).status_code
        == 403
    )

    client, _, _, _ = _client()
    wrong = client.get(
        "/v1/web/identity?email=person@example.com",
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert wrong.status_code == 403

    malformed, _, _, _ = _client(lookup_token="not-a-uuid.secret")  # noqa: S106
    assert (
        malformed.get(
            "/v1/web/identity?email=person@example.com",
            headers={"Authorization": "Bearer not-a-uuid.secret"},
        ).status_code
        == 403
    )


def test_identity_lookup_returns_credential_or_404() -> None:
    client, tenant_id, web, _ = _client()
    web.identities["person@example.com"] = {
        "id": str(uuid4()),
        "email": "person@example.com",
        "role": "editor",
        "api_key": f"rag.{tenant_id}.{uuid4()}.secret",
        "api_key_id": str(uuid4()),
        "created_at": datetime.now(UTC).isoformat(),
    }

    found = client.get(
        "/v1/web/identity?email=person@example.com",
        headers={"Authorization": f"Bearer {LOOKUP_TOKEN}"},
    )
    assert found.status_code == 200
    assert found.json() == {
        "email": "person@example.com",
        "role": "editor",
        "api_key": web.identities["person@example.com"]["api_key"],
    }

    missing = client.get(
        "/v1/web/identity?email=absent@example.com",
        headers={"Authorization": f"Bearer {LOOKUP_TOKEN}"},
    )
    assert missing.status_code == 404


def test_admin_grants_lists_and_revokes_web_access() -> None:
    client, _, web, keys = _client()

    created = client.post(
        "/v1/admin/web-identities",
        headers={**_auth(), "Idempotency-Key": IDEMPOTENCY_KEY},
        json={"email": "  New.Person@Example.COM ", "role": "editor"},
    )
    assert created.status_code == 201
    body = created.json()
    assert body["email"] == "new.person@example.com"
    assert body["role"] == "editor"
    assert body["api_key"].startswith("rag.")
    assert keys.issued == [("new.person@example.com", frozenset({Scope.READ, Scope.WRITE}))]

    listed = client.get("/v1/admin/web-identities", headers=_auth())
    assert listed.status_code == 200
    assert [row["email"] for row in listed.json()] == ["new.person@example.com"]

    removed = client.delete(f"/v1/admin/web-identities/{body['id']}", headers=_auth())
    assert removed.status_code == 204
    assert len(keys.revoked) == 1
    assert web.identities == {}

    missing = client.delete(f"/v1/admin/web-identities/{body['id']}", headers=_auth())
    assert missing.status_code == 404


def test_admin_grant_rejects_duplicates_bad_input_and_grant_errors() -> None:
    client, _, _, keys = _client()
    headers = {**_auth(), "Idempotency-Key": IDEMPOTENCY_KEY}

    duplicate = client.post(
        "/v1/admin/web-identities",
        headers=headers,
        json={"email": "taken@example.com", "role": "viewer"},
    )
    assert duplicate.status_code == 201

    again = client.post(
        "/v1/admin/web-identities",
        headers={**_auth(), "Idempotency-Key": f"{IDEMPOTENCY_KEY}-second"},
        json={"email": "taken@example.com", "role": "viewer"},
    )
    assert again.status_code == 409

    bad_email = client.post(
        "/v1/admin/web-identities", headers=headers, json={"email": "nope", "role": "viewer"}
    )
    assert bad_email.status_code == 422

    bad_role = client.post(
        "/v1/admin/web-identities",
        headers=headers,
        json={"email": "other@example.com", "role": "superuser"},
    )
    assert bad_role.status_code == 422

    keys.raise_on_issue = InvalidKeyGrant("nope")
    denied = client.post(
        "/v1/admin/web-identities",
        headers={**_auth(), "Idempotency-Key": f"{IDEMPOTENCY_KEY}-third"},
        json={"email": "denied@example.com", "role": "viewer"},
    )
    assert denied.status_code == 403

    keys.raise_on_issue = IdempotencyConflict("reused")
    conflicted = client.post(
        "/v1/admin/web-identities",
        headers={**_auth(), "Idempotency-Key": f"{IDEMPOTENCY_KEY}-fourth"},
        json={"email": "conflict@example.com", "role": "viewer"},
    )
    assert conflicted.status_code == 409


def test_admin_grant_rolls_back_the_key_when_identity_insert_conflicts() -> None:
    client, _, web, keys = _client()
    web.fail_create = True

    response = client.post(
        "/v1/admin/web-identities",
        headers={**_auth(), "Idempotency-Key": IDEMPOTENCY_KEY},
        json={"email": "race@example.com", "role": "viewer"},
    )

    assert response.status_code == 409
    assert len(keys.revoked) == 1
