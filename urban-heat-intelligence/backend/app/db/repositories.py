"""MongoDB repositories for `users` and `audit_logs` with strict secret safety."""

from __future__ import annotations

import inspect
from datetime import datetime, timezone
from typing import Any

try:
    from bson import ObjectId
except Exception:  # pragma: no cover - bson is bundled with pymongo
    ObjectId = None  # type: ignore[assignment]


VALID_ROLES = ("standard_user", "analyst", "admin")
VALID_ACCOUNT_STATUSES = ("active", "deactivated")
_MAX_SESSIONS_PER_USER = 20
_MAX_REVOKED_FAMILIES = 30
_SENSITIVE_DETAIL_KEYS = (
    "password",
    "passwd",
    "hash",
    "token",
    "secret",
    "cookie",
    "authorization",
    "mongodb_uri",
    "uri",
)


class DuplicateEmailError(ValueError):
    """Raised when registering an email address that already exists."""


class InvalidIdentifierError(ValueError):
    """Raised when a supplied MongoDB ObjectId string is malformed."""


def parse_object_id(raw_id: str) -> Any:
    """Parse a hex string into bson.ObjectId cleanly."""
    if ObjectId is None:
        return raw_id
    cleaned = str(raw_id).strip()
    if not ObjectId.is_valid(cleaned):
        raise InvalidIdentifierError(f"Invalid user identifier: '{cleaned}'")
    return ObjectId(cleaned)


def _format_dt(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    return str(value)


def _ensure_utc(dt: Any) -> datetime | None:
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    return None


def serialize_user_doc(doc: dict[str, Any]) -> dict[str, Any]:
    """Serialize a MongoDB user document into a safe API payload (never leaks secrets)."""
    return {
        "id": str(doc["_id"]),
        "full_name": str(doc.get("full_name", "")),
        "email": str(doc.get("email", "")),
        "role": str(doc.get("role", "standard_user")),
        "account_status": str(doc.get("account_status", "active")),
        "organization": doc.get("organization"),
        "job_title": doc.get("job_title"),
        "dashboard_preferences": dict(doc.get("dashboard_preferences") or {}),
        "created_at": _format_dt(doc.get("created_at")),
        "updated_at": _format_dt(doc.get("updated_at")),
        "last_login_at": _format_dt(doc.get("last_login_at")),
    }


def sanitize_audit_details(details: dict[str, Any] | None) -> dict[str, Any]:
    """Recursively redact sensitive keys before writing to `audit_logs`."""
    if not isinstance(details, dict):
        return {}
    clean: dict[str, Any] = {}
    for key, val in details.items():
        lower_k = str(key).lower()
        if any(marker in lower_k for marker in _SENSITIVE_DETAIL_KEYS):
            clean[key] = "[REDACTED]"
        elif isinstance(val, dict):
            clean[key] = sanitize_audit_details(val)
        elif isinstance(val, list):
            clean[key] = [
                sanitize_audit_details(item) if isinstance(item, dict) else item for item in val
            ]
        else:
            clean[key] = val
    return clean


async def _collect_cursor(collection: Any, filter_doc: dict[str, Any], *, projection: dict[str, Any] | None, sort: list[tuple[str, int]], skip: int, limit: int) -> list[dict[str, Any]]:
    # Use getattr_static so PyMongo's AsyncCollection.__getattr__ does not synthesize a fake subcollection.
    if inspect.getattr_static(collection, "find_list", None) is not None:
        return await collection.find_list(
            filter_doc,
            projection=projection,
            sort=sort,
            skip=skip,
            limit=limit,
        )
    cursor = collection.find(filter_doc, projection)
    if sort:
        cursor = cursor.sort(sort)
    if skip:
        cursor = cursor.skip(skip)
    if limit:
        cursor = cursor.limit(limit)
    if inspect.getattr_static(cursor, "to_list", None) is not None:
        return await cursor.to_list(length=limit or 100)
    return [doc async for doc in cursor]


class UserRepository:
    """Data-access layer for the `users` collection."""

    def __init__(self, db: Any) -> None:
        self.collection = db["users"]

    async def find_by_email(self, normalized_email: str) -> dict[str, Any] | None:
        return await self.collection.find_one({"email": normalized_email})

    async def find_by_id(self, user_id: str) -> dict[str, Any] | None:
        oid = parse_object_id(user_id)
        return await self.collection.find_one({"_id": oid})

    async def create_user(
        self,
        *,
        full_name: str,
        normalized_email: str,
        password_hash: str,
        organization: str | None = None,
        job_title: str | None = None,
    ) -> dict[str, Any]:
        """Insert a new Standard User (`role` fixed to `standard_user`)."""
        existing = await self.find_by_email(normalized_email)
        if existing is not None:
            raise DuplicateEmailError("An account with this email already exists.")

        now = datetime.now(timezone.utc)
        doc: dict[str, Any] = {
            "full_name": full_name.strip(),
            "email": normalized_email,
            "password_hash": password_hash,
            "role": "standard_user",
            "account_status": "active",
            "organization": organization.strip() if organization else None,
            "job_title": job_title.strip() if job_title else None,
            "dashboard_preferences": {},
            "sessions": [],
            "revoked_families": [],
            "created_at": now,
            "updated_at": now,
            "last_login_at": None,
        }
        try:
            res = await self.collection.insert_one(doc)
        except Exception as exc:
            if "duplicate key" in str(exc).lower() or "e11000" in str(exc).lower():
                raise DuplicateEmailError("An account with this email already exists.") from exc
            raise
        doc["_id"] = res.inserted_id
        return doc

    async def record_login_session(
        self,
        *,
        user_id: str,
        jti: str,
        family_id: str,
        token_hash: str,
        expires_at: datetime,
    ) -> None:
        """Append a new refresh session entry and update `last_login_at`."""
        oid = parse_object_id(user_id)
        user = await self.collection.find_one({"_id": oid})
        if not user:
            return
        now = datetime.now(timezone.utc)
        sessions = list(user.get("sessions") or [])
        sessions = [s for s in sessions if _ensure_utc(s.get("expires_at")) and _ensure_utc(s.get("expires_at")) > now][-(_MAX_SESSIONS_PER_USER - 1):]
        sessions.append(
            {
                "jti": jti,
                "family_id": family_id,
                "token_hash": token_hash,
                "created_at": now,
                "expires_at": expires_at,
                "rotated_at": None,
                "revoked_at": None,
                "replaced_by": None,
            }
        )
        await self.collection.update_one(
            {"_id": oid},
            {"$set": {"sessions": sessions, "last_login_at": now, "updated_at": now}},
        )

    async def rotate_refresh_session(
        self,
        *,
        user_id: str,
        old_jti: str,
        family_id: str,
        old_token_hash: str,
        new_jti: str,
        new_token_hash: str,
        new_expires_at: datetime,
    ) -> tuple[str, dict[str, Any] | None]:
        """Rotate a refresh session or revoke its family on reuse detection.

        Returns `(status, user_doc)` where `status` is one of:
        `"ok"`, `"user_not_found"`, `"inactive"`, `"invalid_session"`, `"reuse_detected"`.
        """
        oid = parse_object_id(user_id)
        user = await self.collection.find_one({"_id": oid})
        if user is None:
            return "user_not_found", None
        if user.get("account_status", "active") != "active":
            return "inactive", user

        now = datetime.now(timezone.utc)
        revoked_families = list(user.get("revoked_families") or [])
        if family_id in revoked_families:
            return "reuse_detected", user

        sessions = list(user.get("sessions") or [])
        match_idx = next(
            (i for i, s in enumerate(sessions) if s.get("jti") == old_jti and s.get("family_id") == family_id),
            None,
        )
        if match_idx is None:
            return "invalid_session", user

        entry = sessions[match_idx]
        # Detect reuse of a previously rotated or revoked refresh token!
        if entry.get("rotated_at") is not None or entry.get("revoked_at") is not None:
            for sess in sessions:
                if sess.get("family_id") == family_id and sess.get("revoked_at") is None:
                    sess["revoked_at"] = now
            revoked_families = (revoked_families + [family_id])[-_MAX_REVOKED_FAMILIES:]
            await self.collection.update_one(
                {"_id": oid},
                {"$set": {"sessions": sessions, "revoked_families": revoked_families, "updated_at": now}},
            )
            return "reuse_detected", user

        exp_dt = _ensure_utc(entry.get("expires_at"))
        if entry.get("token_hash") != old_token_hash or exp_dt is None or exp_dt <= now:
            return "invalid_session", user

        entry["rotated_at"] = now
        entry["replaced_by"] = new_jti
        sessions[match_idx] = entry
        sessions.append(
            {
                "jti": new_jti,
                "family_id": family_id,
                "token_hash": new_token_hash,
                "created_at": now,
                "expires_at": new_expires_at,
                "rotated_at": None,
                "revoked_at": None,
                "replaced_by": None,
            }
        )
        sessions = sessions[-_MAX_SESSIONS_PER_USER:]
        await self.collection.update_one(
            {"_id": oid},
            {"$set": {"sessions": sessions, "updated_at": now}},
        )
        return "ok", user

    async def revoke_session_family(self, user_id: str, family_id: str) -> None:
        oid = parse_object_id(user_id)
        user = await self.collection.find_one({"_id": oid})
        if not user:
            return
        now = datetime.now(timezone.utc)
        sessions = list(user.get("sessions") or [])
        for sess in sessions:
            if sess.get("family_id") == family_id and sess.get("revoked_at") is None:
                sess["revoked_at"] = now
        revoked_families = list(user.get("revoked_families") or [])
        if family_id not in revoked_families:
            revoked_families = (revoked_families + [family_id])[-_MAX_REVOKED_FAMILIES:]
        await self.collection.update_one(
            {"_id": oid},
            {"$set": {"sessions": sessions, "revoked_families": revoked_families, "updated_at": now}},
        )

    async def update_profile(self, user_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        """Update permitted user profile fields (`full_name`, `organization`, `job_title`, `dashboard_preferences`)."""
        oid = parse_object_id(user_id)
        allowed: dict[str, Any] = {}
        if "full_name" in updates and updates["full_name"] is not None:
            allowed["full_name"] = str(updates["full_name"]).strip()
        if "organization" in updates:
            val = updates["organization"]
            allowed["organization"] = str(val).strip() if val else None
        if "job_title" in updates:
            val = updates["job_title"]
            allowed["job_title"] = str(val).strip() if val else None
        if "dashboard_preferences" in updates and isinstance(updates["dashboard_preferences"], dict):
            allowed["dashboard_preferences"] = dict(updates["dashboard_preferences"])

        allowed["updated_at"] = datetime.now(timezone.utc)
        await self.collection.update_one({"_id": oid}, {"$set": allowed})
        return await self.collection.find_one({"_id": oid})

    async def update_password_hash(self, user_id: str, new_password_hash: str) -> None:
        """Replace password hash and revoke active refresh sessions."""
        oid = parse_object_id(user_id)
        user = await self.collection.find_one({"_id": oid})
        if not user:
            return
        now = datetime.now(timezone.utc)
        revoked_families = list(user.get("revoked_families") or [])
        for sess in user.get("sessions") or []:
            fid = sess.get("family_id")
            if fid and fid not in revoked_families:
                revoked_families.append(fid)
        await self.collection.update_one(
            {"_id": oid},
            {
                "$set": {
                    "password_hash": new_password_hash,
                    "sessions": [],
                    "revoked_families": revoked_families[-_MAX_REVOKED_FAMILIES:],
                    "updated_at": now,
                }
            },
        )

    async def update_role(self, user_id: str, role: str) -> dict[str, Any] | None:
        if role not in VALID_ROLES:
            raise ValueError(f"Unsupported role: '{role}'")
        oid = parse_object_id(user_id)
        now = datetime.now(timezone.utc)
        await self.collection.update_one(
            {"_id": oid}, {"$set": {"role": role, "updated_at": now}}
        )
        return await self.collection.find_one({"_id": oid})

    async def update_account_status(self, user_id: str, account_status: str) -> dict[str, Any] | None:
        if account_status not in VALID_ACCOUNT_STATUSES:
            raise ValueError(f"Unsupported account status: '{account_status}'")
        oid = parse_object_id(user_id)
        now = datetime.now(timezone.utc)
        update_doc: dict[str, Any] = {"account_status": account_status, "updated_at": now}
        if account_status == "deactivated":
            update_doc["sessions"] = []
        await self.collection.update_one({"_id": oid}, {"$set": update_doc})
        return await self.collection.find_one({"_id": oid})

    async def list_users(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        role: str | None = None,
        account_status: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        query: dict[str, Any] = {}
        if role:
            query["role"] = role
        if account_status:
            query["account_status"] = account_status
        total = await self.collection.count_documents(query)
        docs = await _collect_cursor(
            self.collection,
            query,
            projection={"password_hash": 0, "sessions": 0, "revoked_families": 0},
            sort=[("created_at", -1)],
            skip=offset,
            limit=limit,
        )
        return [serialize_user_doc(d) for d in docs], int(total)


class AuditLogRepository:
    """Append-only sanitized audit log repository backed by `audit_logs`."""

    def __init__(self, db: Any) -> None:
        self.collection = db["audit_logs"]

    async def record_event(
        self,
        *,
        action: str,
        user_id: str | None = None,
        actor_role: str | None = None,
        success: bool = True,
        details: dict[str, Any] | None = None,
        ip_address: str | None = None,
    ) -> str:
        doc = {
            "action": str(action),
            "user_id": str(user_id) if user_id is not None else None,
            "actor_role": actor_role,
            "success": bool(success),
            "details": sanitize_audit_details(details),
            "ip_address": ip_address,
            "timestamp": datetime.now(timezone.utc),
        }
        res = await self.collection.insert_one(doc)
        return str(res.inserted_id)

    async def list_events(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        action: str | None = None,
        user_id: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        query: dict[str, Any] = {}
        if action:
            query["action"] = action
        if user_id:
            query["user_id"] = user_id
        total = await self.collection.count_documents(query)
        docs = await _collect_cursor(
            self.collection,
            query,
            projection=None,
            sort=[("timestamp", -1)],
            skip=offset,
            limit=limit,
        )
        items = [
            {
                "id": str(d["_id"]),
                "action": d.get("action"),
                "user_id": d.get("user_id"),
                "actor_role": d.get("actor_role"),
                "success": bool(d.get("success", True)),
                "details": d.get("details") or {},
                "ip_address": d.get("ip_address"),
                "timestamp": _format_dt(d.get("timestamp")),
            }
            for d in docs
        ]
        return items, int(total)
