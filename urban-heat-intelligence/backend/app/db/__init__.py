"""MongoDB operational database layer (Phase B)."""

from backend.app.db.mongo import DatabaseUnavailableError, MongoManager
from backend.app.db.repositories import (
    AuditLogRepository,
    DuplicateEmailError,
    UserRepository,
    sanitize_audit_details,
    serialize_user_doc,
)

__all__ = [
    "AuditLogRepository",
    "DatabaseUnavailableError",
    "DuplicateEmailError",
    "MongoManager",
    "UserRepository",
    "sanitize_audit_details",
    "serialize_user_doc",
]
