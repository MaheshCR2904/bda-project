"""Password hashing (Argon2id), input validation, JWT issuance, and cookie helpers."""

from __future__ import annotations

import hashlib
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from email_validator import EmailNotValidError, validate_email
from fastapi import Response

_ARGON2 = PasswordHasher(type=Type.ID)
_DUMMY_HASH = _ARGON2.hash("UrbanHeatIntelligence_Dummy#2026!")

_MIN_JWT_SECRET_LEN = 32
_PASSWORD_UPPER_RE = re.compile(r"[A-Z]")
_PASSWORD_LOWER_RE = re.compile(r"[a-z]")
_PASSWORD_DIGIT_RE = re.compile(r"\d")
_PASSWORD_SPECIAL_RE = re.compile(r"[^A-Za-z0-9\s]")


class AuthConfigurationError(RuntimeError):
    """Raised when JWT signing configuration is missing or insecure."""


class InvalidCredentialsError(ValueError):
    """Raised when login or password verification fails."""


class TokenValidationError(ValueError):
    """Raised when an access or refresh JWT fails validation."""


def normalize_and_validate_email(raw_email: str) -> str:
    """Validate email syntax and return a normalized lowercase email address."""
    cleaned = str(raw_email or "").strip()
    if not cleaned:
        raise ValueError("Email address is required.")
    try:
        info = validate_email(cleaned, check_deliverability=False)
        return info.normalized.lower()
    except EmailNotValidError as exc:
        raise ValueError(f"Invalid email address: {exc}") from exc


def validate_password_strength(password: str) -> None:
    """Enforce strong password complexity policy."""
    if not isinstance(password, str) or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(password) > 128:
        raise ValueError("Password must not exceed 128 characters.")
    if not _PASSWORD_UPPER_RE.search(password):
        raise ValueError("Password must include at least one uppercase letter.")
    if not _PASSWORD_LOWER_RE.search(password):
        raise ValueError("Password must include at least one lowercase letter.")
    if not _PASSWORD_DIGIT_RE.search(password):
        raise ValueError("Password must include at least one digit.")
    if not _PASSWORD_SPECIAL_RE.search(password):
        raise ValueError("Password must include at least one special character.")


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _ARGON2.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id digest safely."""
    try:
        return bool(_ARGON2.verify(password_hash, plain_password))
    except (VerifyMismatchError, InvalidHashError, ValueError):
        return False


def dummy_password_verify(plain_password: str) -> None:
    """Run constant-cost dummy verification when an email lookup misses."""
    verify_password(plain_password, _DUMMY_HASH)


def hash_refresh_token(raw_token: str) -> str:
    """Hash an opaque/JWT refresh token using SHA-256 before database storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_csrf_token() -> str:
    """Generate a cryptographically random double-submit CSRF token."""
    return secrets.token_urlsafe(32)


class AuthTokenService:
    """Issues and validates signed access/refresh JWTs and manages auth cookies."""

    def __init__(
        self,
        auth_settings: dict[str, Any] | None = None,
        environment: str = "development",
        secret_key: str | None = None,
    ) -> None:
        cfg = auth_settings or {}
        self.environment = environment.lower()
        self.algorithm = str(cfg.get("algorithm", "HS256"))
        self.issuer = str(cfg.get("issuer", "urban-heat-intelligence"))
        self.audience = str(cfg.get("audience", "urban-heat-intelligence-client"))
        self.access_expire_minutes = max(1, int(cfg.get("access_token_expire_minutes", 15)))
        self.refresh_expire_days = max(1, int(cfg.get("refresh_token_expire_days", 7)))
        self.refresh_cookie_name = str(cfg.get("refresh_cookie_name", "uhi_refresh_token"))
        self.csrf_cookie_name = str(cfg.get("csrf_cookie_name", "uhi_csrf_token"))
        self.cookie_samesite = str(cfg.get("cookie_samesite", "lax")).lower()
        if self.cookie_samesite not in {"lax", "strict", "none"}:
            self.cookie_samesite = "lax"
        # Enforce Secure cookies in production regardless of YAML default.
        self.cookie_secure = True if self.environment == "production" else bool(
            cfg.get("cookie_secure", False)
        )
        self._explicit_secret = secret_key

    def _resolve_secret(self) -> str:
        raw = (
            self._explicit_secret
            if self._explicit_secret is not None
            else os.getenv("JWT_SECRET_KEY", "")
        ).strip()
        if len(raw) < _MIN_JWT_SECRET_LEN:
            raise AuthConfigurationError(
                f"JWT_SECRET_KEY must be configured in .env with at least {_MIN_JWT_SECRET_LEN} characters."
            )
        return raw

    @property
    def is_configured(self) -> bool:
        try:
            self._resolve_secret()
            return True
        except AuthConfigurationError:
            return False

    def create_access_token(self, *, user_id: str, role: str) -> tuple[str, int]:
        """Return `(jwt_string, expires_in_seconds)` for an authenticated user."""
        secret = self._resolve_secret()
        now = datetime.now(timezone.utc)
        expires_delta = timedelta(minutes=self.access_expire_minutes)
        exp = now + expires_delta
        payload = {
            "sub": user_id,
            "role": role,
            "type": "access",
            "jti": secrets.token_hex(16),
            "iss": self.issuer,
            "aud": self.audience,
            "iat": int(now.timestamp()),
            "exp": int(exp.timestamp()),
        }
        encoded = jwt.encode(payload, secret, algorithm=self.algorithm)
        return encoded, int(expires_delta.total_seconds())

    def create_refresh_token(
        self, *, user_id: str, family_id: str | None = None
    ) -> tuple[str, str, str, datetime]:
        """Return `(raw_refresh_jwt, jti, family_id, expires_at_utc)`."""
        secret = self._resolve_secret()
        now = datetime.now(timezone.utc)
        exp = now + timedelta(days=self.refresh_expire_days)
        jti = secrets.token_hex(16)
        fid = family_id or secrets.token_hex(16)
        payload = {
            "sub": user_id,
            "family_id": fid,
            "type": "refresh",
            "jti": jti,
            "iss": self.issuer,
            "aud": self.audience,
            "iat": int(now.timestamp()),
            "exp": int(exp.timestamp()),
        }
        encoded = jwt.encode(payload, secret, algorithm=self.algorithm)
        return encoded, jti, fid, exp

    def decode_token(self, raw_token: str, *, expected_type: str) -> dict[str, Any]:
        """Validate signature, expiry, issuer, audience, and exact token type."""
        secret = self._resolve_secret()
        try:
            payload = jwt.decode(
                raw_token,
                secret,
                algorithms=[self.algorithm],
                issuer=self.issuer,
                audience=self.audience,
                options={"require": ["exp", "iat", "sub", "jti", "type"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise TokenValidationError("Token has expired.") from exc
        except jwt.InvalidTokenError as exc:
            raise TokenValidationError(f"Invalid authentication token: {exc}") from exc

        if payload.get("type") != expected_type:
            raise TokenValidationError(f"Invalid token type; expected '{expected_type}'.")
        return payload

    def set_auth_cookies(
        self, response: Response, *, refresh_token: str, csrf_token: str
    ) -> None:
        """Attach HttpOnly refresh cookie and readable double-submit CSRF cookie."""
        max_age = self.refresh_expire_days * 86400
        response.set_cookie(
            key=self.refresh_cookie_name,
            value=refresh_token,
            httponly=True,
            secure=self.cookie_secure,
            samesite=self.cookie_samesite,
            max_age=max_age,
            path="/api/auth",
        )
        response.set_cookie(
            key=self.csrf_cookie_name,
            value=csrf_token,
            httponly=False,
            secure=self.cookie_secure,
            samesite=self.cookie_samesite,
            max_age=max_age,
            path="/",
        )

    def clear_auth_cookies(self, response: Response) -> None:
        """Expire refresh and CSRF cookies cleanly on logout/revocation."""
        response.delete_cookie(
            key=self.refresh_cookie_name,
            path="/api/auth",
            httponly=True,
            secure=self.cookie_secure,
            samesite=self.cookie_samesite,
        )
        response.delete_cookie(
            key=self.csrf_cookie_name,
            path="/",
            httponly=False,
            secure=self.cookie_secure,
            samesite=self.cookie_samesite,
        )
