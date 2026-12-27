"""Authentication, JWT rotation, Argon2id hashing, and RBAC package (Phase B)."""

from backend.app.auth.dependencies import (
    get_current_user,
    require_admin,
    require_analyst_or_admin,
    require_roles,
)
from backend.app.auth.security import (
    AuthConfigurationError,
    AuthTokenService,
    InvalidCredentialsError,
    TokenValidationError,
    hash_password,
    hash_refresh_token,
    normalize_and_validate_email,
    validate_password_strength,
    verify_password,
)

__all__ = [
    "AuthConfigurationError",
    "AuthTokenService",
    "InvalidCredentialsError",
    "TokenValidationError",
    "get_current_user",
    "hash_password",
    "hash_refresh_token",
    "normalize_and_validate_email",
    "require_admin",
    "require_analyst_or_admin",
    "require_roles",
    "validate_password_strength",
    "verify_password",
]
