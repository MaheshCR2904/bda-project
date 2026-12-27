"""Authentication, profile management, and admin RBAC routers."""

from __future__ import annotations

import hmac
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from backend.app.auth.dependencies import (
    get_current_user,
    get_db,
    get_token_service,
    require_admin,
    require_analyst_or_admin,
)
from backend.app.auth.security import (
    AuthConfigurationError,
    TokenValidationError,
    dummy_password_verify,
    generate_csrf_token,
    hash_password,
    hash_refresh_token,
    normalize_and_validate_email,
    validate_password_strength,
    verify_password,
)
from backend.app.db.repositories import (
    AuditLogRepository,
    DuplicateEmailError,
    InvalidIdentifierError,
    UserRepository,
    serialize_user_doc,
)


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=8, max_length=128)
    organization: str | None = Field(default=None, max_length=160)
    job_title: str | None = Field(default=None, max_length=120)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


class UpdateProfileRequest(BaseModel):
    # Forbid extra fields so `role`, `email`, or `account_status` tampering fails with 422.
    model_config = ConfigDict(extra="forbid")
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    organization: str | None = Field(default=None, max_length=160)
    job_title: str | None = Field(default=None, max_length=120)
    dashboard_preferences: dict[str, Any] | None = None


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class AdminRoleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["standard_user", "analyst", "admin"]


class AdminStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account_status: Literal["active", "deactivated"]


auth_router = APIRouter(prefix="/api/auth", tags=["Authentication"])
admin_router = APIRouter(prefix="/api/admin", tags=["Administration"])
analyst_router = APIRouter(prefix="/api/analyst", tags=["Analyst"])


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _verify_csrf_for_cookie_request(request: Request, token_service: Any) -> None:
    cookie_csrf = request.cookies.get(token_service.csrf_cookie_name, "")
    header_csrf = request.headers.get("X-CSRF-Token", "")
    if not cookie_csrf or not header_csrf or not hmac.compare_digest(cookie_csrf, header_csrf):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing or invalid CSRF verification token.",
        )


@auth_router.post("/register", status_code=status.HTTP_201_CREATED)
async def register_user(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Any = Depends(get_db),
    token_service: Any = Depends(get_token_service),
) -> dict[str, Any]:
    """Register a new standard_user account with Argon2id hashing."""
    try:
        normalized_email = normalize_and_validate_email(payload.email)
        validate_password_strength(payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    user_repo = UserRepository(db)
    audit_repo = AuditLogRepository(db)
    pw_hash = hash_password(payload.password)

    try:
        user_doc = await user_repo.create_user(
            full_name=payload.full_name,
            normalized_email=normalized_email,
            password_hash=pw_hash,
            organization=payload.organization,
            job_title=payload.job_title,
        )
    except DuplicateEmailError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    user_id = str(user_doc["_id"])
    try:
        access_token, expires_in = token_service.create_access_token(
            user_id=user_id, role="standard_user"
        )
        refresh_token, jti, family_id, exp_dt = token_service.create_refresh_token(user_id=user_id)
    except AuthConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc

    await user_repo.record_login_session(
        user_id=user_id,
        jti=jti,
        family_id=family_id,
        token_hash=hash_refresh_token(refresh_token),
        expires_at=exp_dt,
    )
    await audit_repo.record_event(
        action="register",
        user_id=user_id,
        actor_role="standard_user",
        success=True,
        details={"role_assigned": "standard_user"},
        ip_address=_client_ip(request),
    )

    csrf_token = generate_csrf_token()
    token_service.set_auth_cookies(response, refresh_token=refresh_token, csrf_token=csrf_token)

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "csrf_token": csrf_token,
        "user": serialize_user_doc(user_doc),
    }


@auth_router.post("/login")
async def login_user(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Any = Depends(get_db),
    token_service: Any = Depends(get_token_service),
) -> dict[str, Any]:
    """Authenticate user credentials without enumerating emails and issue rotating tokens."""
    audit_repo = AuditLogRepository(db)
    user_repo = UserRepository(db)
    ip_addr = _client_ip(request)

    try:
        normalized_email = normalize_and_validate_email(payload.email)
    except ValueError:
        dummy_password_verify(payload.password)
        await audit_repo.record_event(
            action="login_failed",
            user_id=None,
            success=False,
            details={"reason": "invalid_email_format"},
            ip_address=ip_addr,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    user_doc = await user_repo.find_by_email(normalized_email)
    if user_doc is None:
        dummy_password_verify(payload.password)
        await audit_repo.record_event(
            action="login_failed",
            user_id=None,
            success=False,
            details={"reason": "invalid_credentials"},
            ip_address=ip_addr,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if not verify_password(payload.password, str(user_doc.get("password_hash", ""))):
        await audit_repo.record_event(
            action="login_failed",
            user_id=str(user_doc["_id"]),
            actor_role=user_doc.get("role"),
            success=False,
            details={"reason": "invalid_credentials"},
            ip_address=ip_addr,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if user_doc.get("account_status", "active") != "active":
        await audit_repo.record_event(
            action="login_failed",
            user_id=str(user_doc["_id"]),
            actor_role=user_doc.get("role"),
            success=False,
            details={"reason": "account_deactivated"},
            ip_address=ip_addr,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated. Contact an administrator.",
        )

    user_id = str(user_doc["_id"])
    role = str(user_doc.get("role", "standard_user"))
    try:
        access_token, expires_in = token_service.create_access_token(user_id=user_id, role=role)
        refresh_token, jti, family_id, exp_dt = token_service.create_refresh_token(user_id=user_id)
    except AuthConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc

    await user_repo.record_login_session(
        user_id=user_id,
        jti=jti,
        family_id=family_id,
        token_hash=hash_refresh_token(refresh_token),
        expires_at=exp_dt,
    )
    updated_user = await user_repo.find_by_id(user_id) or user_doc
    await audit_repo.record_event(
        action="login_success",
        user_id=user_id,
        actor_role=role,
        success=True,
        details={"session_family": family_id[:8]},
        ip_address=ip_addr,
    )

    csrf_token = generate_csrf_token()
    token_service.set_auth_cookies(response, refresh_token=refresh_token, csrf_token=csrf_token)

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "csrf_token": csrf_token,
        "user": serialize_user_doc(updated_user),
    }


@auth_router.post("/refresh")
async def refresh_session(
    request: Request,
    response: Response,
    db: Any = Depends(get_db),
    token_service: Any = Depends(get_token_service),
) -> dict[str, Any]:
    """Rotate HttpOnly refresh cookie with double-submit CSRF check & reuse detection."""
    _verify_csrf_for_cookie_request(request, token_service)

    raw_refresh = request.cookies.get(token_service.refresh_cookie_name)
    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh session cookie missing.",
        )

    try:
        payload = token_service.decode_token(raw_refresh, expected_type="refresh")
    except AuthConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except TokenValidationError as exc:
        token_service.clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)
        ) from exc

    user_id = str(payload["sub"])
    old_jti = str(payload["jti"])
    family_id = str(payload.get("family_id", ""))
    if not family_id:
        token_service.clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed refresh session."
        )

    new_refresh, new_jti, _, new_exp = token_service.create_refresh_token(
        user_id=user_id, family_id=family_id
    )
    user_repo = UserRepository(db)
    audit_repo = AuditLogRepository(db)

    rot_status, user_doc = await user_repo.rotate_refresh_session(
        user_id=user_id,
        old_jti=old_jti,
        family_id=family_id,
        old_token_hash=hash_refresh_token(raw_refresh),
        new_jti=new_jti,
        new_token_hash=hash_refresh_token(new_refresh),
        new_expires_at=new_exp,
    )

    if rot_status == "reuse_detected":
        token_service.clear_auth_cookies(response)
        await audit_repo.record_event(
            action="refresh_reuse_detected",
            user_id=user_id,
            actor_role=user_doc.get("role") if user_doc else None,
            success=False,
            details={"family_revoked": family_id[:8]},
            ip_address=_client_ip(request),
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token reuse detected. Session family has been revoked.",
        )

    if rot_status == "inactive":
        token_service.clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is deactivated.",
        )

    if rot_status != "ok" or user_doc is None:
        token_service.clear_auth_cookies(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh session expired or revoked.",
        )

    role = str(user_doc.get("role", "standard_user"))
    access_token, expires_in = token_service.create_access_token(user_id=user_id, role=role)
    csrf_token = generate_csrf_token()
    token_service.set_auth_cookies(response, refresh_token=new_refresh, csrf_token=csrf_token)

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "csrf_token": csrf_token,
        "user": serialize_user_doc(user_doc),
    }


@auth_router.post("/logout")
async def logout_user(
    request: Request,
    response: Response,
    db: Any = Depends(get_db),
    token_service: Any = Depends(get_token_service),
) -> dict[str, Any]:
    """Revoke current refresh token family and clear authentication cookies."""
    raw_refresh = request.cookies.get(token_service.refresh_cookie_name)
    if raw_refresh:
        _verify_csrf_for_cookie_request(request, token_service)
        try:
            payload = token_service.decode_token(raw_refresh, expected_type="refresh")
            user_id = str(payload["sub"])
            family_id = str(payload.get("family_id", ""))
            user_repo = UserRepository(db)
            audit_repo = AuditLogRepository(db)
            if family_id:
                await user_repo.revoke_session_family(user_id, family_id)
            await audit_repo.record_event(
                action="logout",
                user_id=user_id,
                success=True,
                details={"session_family": family_id[:8] if family_id else None},
                ip_address=_client_ip(request),
            )
        except Exception:
            pass

    token_service.clear_auth_cookies(response)
    return {"status": "logged_out", "message": "Session terminated."}


@auth_router.get("/me")
async def get_my_profile(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    """Return the authenticated user's profile (no password hashes or tokens)."""
    return {"user": current_user}


@auth_router.patch("/me")
async def update_my_profile(
    payload: UpdateProfileRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Update permitted profile attributes only (`role` and `email` cannot be altered)."""
    user_repo = UserRepository(db)
    audit_repo = AuditLogRepository(db)
    updates = payload.model_dump(exclude_unset=True)
    updated = await user_repo.update_profile(current_user["id"], updates)
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    await audit_repo.record_event(
        action="profile_update",
        user_id=current_user["id"],
        actor_role=current_user["role"],
        success=True,
        details={"updated_fields": sorted(updates.keys())},
        ip_address=_client_ip(request),
    )
    return {"user": serialize_user_doc(updated)}


@auth_router.post("/change-password")
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: Any = Depends(get_db),
    token_service: Any = Depends(get_token_service),
) -> dict[str, Any]:
    """Verify current Argon2id password, enforce strength, update hash, and revoke sessions."""
    user_repo = UserRepository(db)
    audit_repo = AuditLogRepository(db)

    user_doc = await user_repo.find_by_id(current_user["id"])
    if user_doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if not verify_password(payload.current_password, str(user_doc.get("password_hash", ""))):
        await audit_repo.record_event(
            action="password_change_failed",
            user_id=current_user["id"],
            actor_role=current_user["role"],
            success=False,
            details={"reason": "wrong_current_password"},
            ip_address=_client_ip(request),
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )

    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="New password must differ from the current password.",
        )

    try:
        validate_password_strength(payload.new_password)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    await user_repo.update_password_hash(current_user["id"], hash_password(payload.new_password))
    await audit_repo.record_event(
        action="password_change",
        user_id=current_user["id"],
        actor_role=current_user["role"],
        success=True,
        details={"sessions_revoked": True},
        ip_address=_client_ip(request),
    )
    token_service.clear_auth_cookies(response)
    return {
        "status": "password_updated",
        "message": "Password updated cleanly. Please sign in again.",
    }


@admin_router.get("/users")
async def admin_list_users(
    role: str | None = Query(default=None),
    account_status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: dict[str, Any] = Depends(require_admin),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Admin-only user directory listing."""
    user_repo = UserRepository(db)
    users, total = await user_repo.list_users(
        limit=limit, offset=offset, role=role, account_status=account_status
    )
    return {"total": total, "limit": limit, "offset": offset, "users": users}


@admin_router.patch("/users/{user_id}/role")
async def admin_update_user_role(
    user_id: str,
    payload: AdminRoleUpdateRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_admin),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Admin-only role assignment (`standard_user`, `analyst`, `admin`)."""
    if user_id == admin_user["id"] and payload.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot remove their own admin role.",
        )
    user_repo = UserRepository(db)
    audit_repo = AuditLogRepository(db)
    try:
        updated = await user_repo.update_role(user_id, payload.role)
    except InvalidIdentifierError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    await audit_repo.record_event(
        action="role_change",
        user_id=admin_user["id"],
        actor_role=admin_user["role"],
        success=True,
        details={"target_user_id": user_id, "new_role": payload.role},
        ip_address=_client_ip(request),
    )
    return {"user": serialize_user_doc(updated)}


@admin_router.patch("/users/{user_id}/status")
async def admin_update_user_status(
    user_id: str,
    payload: AdminStatusUpdateRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_admin),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Admin-only account activation / deactivation."""
    if user_id == admin_user["id"] and payload.account_status == "deactivated":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot deactivate their own active account.",
        )
    user_repo = UserRepository(db)
    audit_repo = AuditLogRepository(db)
    try:
        updated = await user_repo.update_account_status(user_id, payload.account_status)
    except InvalidIdentifierError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    action_name = (
        "account_deactivated" if payload.account_status == "deactivated" else "account_activated"
    )
    await audit_repo.record_event(
        action=action_name,
        user_id=admin_user["id"],
        actor_role=admin_user["role"],
        success=True,
        details={"target_user_id": user_id, "account_status": payload.account_status},
        ip_address=_client_ip(request),
    )
    return {"user": serialize_user_doc(updated)}


@admin_router.get("/audit-logs")
async def admin_list_audit_logs(
    action: str | None = Query(default=None),
    user_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _admin: dict[str, Any] = Depends(require_admin),
    db: Any = Depends(get_db),
) -> dict[str, Any]:
    """Admin-only audit log query endpoint (secrets/tokens strictly omitted)."""
    audit_repo = AuditLogRepository(db)
    events, total = await audit_repo.list_events(
        limit=limit, offset=offset, action=action, user_id=user_id
    )
    return {"total": total, "limit": limit, "offset": offset, "events": events}


@analyst_router.get("/workspace-summary")
async def analyst_workspace_summary(
    user: dict[str, Any] = Depends(require_analyst_or_admin),
) -> dict[str, Any]:
    """Analyst/Admin RBAC-protected endpoint confirming elevated workspace permissions."""
    return {
        "status": "authorized",
        "role": user["role"],
        "permissions": [
            "view_geospatial_analytics",
            "access_validated_datasets",
            "save_dashboards",
            "request_analysis_runs",
        ],
    }
