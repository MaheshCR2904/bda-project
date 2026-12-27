"""FastAPI authentication and RBAC permission dependencies."""

from __future__ import annotations

from typing import Any, Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.app.auth.security import AuthConfigurationError, TokenValidationError
from backend.app.db.mongo import DatabaseUnavailableError
from backend.app.db.repositories import UserRepository, serialize_user_doc

_BEARER_SCHEME = HTTPBearer(auto_error=False)


def get_mongo_manager(request: Request) -> Any:
    return request.app.state.mongo_manager


def get_token_service(request: Request) -> Any:
    return request.app.state.token_service


def get_db(request: Request) -> Any:
    manager = get_mongo_manager(request)
    try:
        return manager.get_database()
    except DatabaseUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc


async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_BEARER_SCHEME),
) -> dict[str, Any]:
    """Authenticate Bearer access JWT, fetch active user from MongoDB, and enforce active status."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_service = get_token_service(request)
    try:
        payload = token_service.decode_token(credentials.credentials, expected_type="access")
    except AuthConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except TokenValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    db = get_db(request)
    user_repo = UserRepository(db)
    try:
        user_doc = await user_repo.find_by_id(str(payload["sub"]))
    except Exception:
        user_doc = None

    if user_doc is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if user_doc.get("account_status", "active") != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is deactivated.",
        )

    return serialize_user_doc(user_doc)


def require_roles(*allowed_roles: str) -> Callable[..., Any]:
    """Reusable RBAC dependency checking that the current active user holds one of `allowed_roles`."""
    allowed = set(allowed_roles)

    async def _role_guard(
        current_user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if current_user.get("role") not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient permissions. Required role: {', '.join(sorted(allowed))}.",
            )
        return current_user

    return _role_guard


require_admin = require_roles("admin")
require_analyst_or_admin = require_roles("analyst", "admin")
