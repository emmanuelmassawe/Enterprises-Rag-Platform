"""Web sign-in identity administration plus the proxy lookup endpoint."""

from __future__ import annotations

import hmac
import re
from typing import Annotated, Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.exc import IntegrityError

from rag.api.dependencies import _key_service, require_scope
from rag.core.errors import ProblemException
from rag.domain.auth import IdempotencyConflict, InvalidKeyGrant, Principal, Scope
from rag.domain.ports.api_keys import ApiKeyApplication
from rag.domain.ports.web import WebRepository

router = APIRouter(prefix="/v1", tags=["Web identities"])
AdminPrincipal = Annotated[Principal, Depends(require_scope(Scope.ADMIN))]

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
_ROLE_SCOPES: dict[str, frozenset[Scope]] = {
    "viewer": frozenset({Scope.READ}),
    "editor": frozenset({Scope.READ, Scope.WRITE}),
    "admin": frozenset({Scope.READ, Scope.WRITE, Scope.ADMIN}),
}


class WebIdentityInput(BaseModel):
    """Validated request to grant a person web access."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=320)
    role: Literal["viewer", "editor", "admin"]

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not _EMAIL_RE.match(normalized):
            raise ValueError("email must be a valid address")
        return normalized


class WebIdentityPublic(BaseModel):
    """Non-secret identity metadata for the admin list."""

    id: str
    email: str
    role: str
    created_at: str | None = None


class WebIdentityCreated(WebIdentityPublic):
    """One-time issuance response including the person's API key."""

    api_key: str


def _repo(request: Request) -> WebRepository:
    repository = getattr(request.app.state, "web_repository", None)
    if repository is None:
        raise ProblemException(
            503, "dependency_unavailable", "Unavailable", "Workspace storage is unavailable."
        )
    return cast(WebRepository, repository)


def _public(row: dict[str, object]) -> WebIdentityPublic:
    return WebIdentityPublic(
        id=str(row["id"]),
        email=str(row["email"]),
        role=str(row["role"]),
        created_at=str(row["created_at"]) if row.get("created_at") else None,
    )


@router.get("/web/identity")
async def lookup_web_identity(
    request: Request,
    email: str = Query(min_length=3, max_length=320),
) -> dict[str, str]:
    """Resolve an approved Google account to its forwarded credential (proxy only)."""
    configured = request.app.state.settings.identity_lookup_token
    if configured is None:
        raise ProblemException(
            403, "permission_denied", "Forbidden", "Identity lookup is not configured."
        )
    expected = configured.get_secret_value().strip()
    supplied = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    if not hmac.compare_digest(supplied, expected):
        raise ProblemException(
            403, "permission_denied", "Forbidden", "Identity lookup is not configured."
        )
    try:
        tenant_id = UUID(expected.split(".", 1)[0])
    except ValueError as exc:
        raise ProblemException(
            403, "permission_denied", "Forbidden", "Identity lookup is not configured."
        ) from exc
    identity = await _repo(request).get_web_identity(tenant_id, email.strip().lower())
    if identity is None or not identity.get("api_key") or not identity.get("role"):
        raise ProblemException(404, "not_found", "Not found", "No web identity matches that email.")
    return {
        "email": str(identity["email"]),
        "role": str(identity["role"]),
        "api_key": str(identity["api_key"]),
    }


@router.get("/admin/web-identities")
async def list_web_identities(
    request: Request,
    principal: AdminPrincipal,
) -> list[WebIdentityPublic]:
    """List people who may sign in to the web workspace."""
    rows = await _repo(request).list_web_identities(principal.tenant_id)
    return [_public(row) for row in rows]


@router.post("/admin/web-identities", status_code=201)
async def create_web_identity(
    payload: WebIdentityInput,
    request: Request,
    principal: AdminPrincipal,
    idempotency_key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=32, max_length=128, pattern=r"^[!-~]+$"),
    ],
) -> WebIdentityCreated:
    """Grant a person access: issues their key, then records the identity."""
    repository = _repo(request)
    if await repository.get_web_identity(principal.tenant_id, payload.email) is not None:
        raise ProblemException(409, "conflict", "Conflict", "That email already has web access.")
    service: ApiKeyApplication = _key_service(request)
    try:
        record, secret = await service.issue(
            principal,
            payload.email,
            _ROLE_SCOPES[payload.role],
            None,
            idempotency_key,
        )
    except InvalidKeyGrant as exc:
        raise ProblemException(
            403, "permission_denied", "Forbidden", "Requested scopes exceed caller authority."
        ) from exc
    except IdempotencyConflict as exc:
        raise ProblemException(
            409,
            "idempotency_conflict",
            "Conflict",
            "This idempotency key was already used. Submit a new key to grant access again.",
        ) from exc
    try:
        identity = await repository.create_web_identity(
            principal.tenant_id, payload.email, payload.role, secret, record.id
        )
    except IntegrityError as exc:
        await service.revoke(principal.tenant_id, record.id)
        raise ProblemException(
            409, "conflict", "Conflict", "That email already has web access."
        ) from exc
    created = _public(identity)
    return WebIdentityCreated(**created.model_dump(), api_key=secret)


@router.delete("/admin/web-identities/{identity_id}", status_code=204)
async def delete_web_identity(
    identity_id: UUID,
    request: Request,
    principal: AdminPrincipal,
) -> Response:
    """Revoke a person's key and remove their sign-in identity."""
    deleted, key_id = await _repo(request).delete_web_identity(principal.tenant_id, identity_id)
    if not deleted:
        raise ProblemException(404, "not_found", "Not found", "Web identity was not found.")
    if key_id is not None:
        await _key_service(request).revoke(principal.tenant_id, key_id)
    return Response(status_code=204)
