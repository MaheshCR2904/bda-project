"""Centralized MongoDB connection lifecycle, index management, and diagnostics."""

from __future__ import annotations

import asyncio
import importlib
import os
from typing import Any

from config.loader import get_mongodb_settings
from config.logging_config import setup_logging


class DatabaseUnavailableError(RuntimeError):
    """Raised when MongoDB is not configured or unreachable."""

    def __init__(self, message: str, error_category: str = "unavailable") -> None:
        super().__init__(message)
        self.error_category = error_category


def _classify_mongo_error(exc: Exception) -> str:
    msg = str(exc).lower()
    name = type(exc).__name__.lower()
    if "invaliduri" in name or "escaped" in msg or "rfc 3986" in msg:
        return "invalid_uri_encoding"
    if "authentication" in msg or "auth" in name:
        return "authentication_failed"
    if "dns" in msg or "configurationerror" in name or "srv" in msg:
        return "dns_or_uri_error"
    if "timeout" in msg or "serverselectiontimeouterror" in name:
        return "connection_timeout"
    return "connection_error"


class _SyncCollectionAsyncAdapter:
    """Thread-offloaded async adapter when PyMongo < 4.9 lacks native AsyncMongoClient."""

    def __init__(self, sync_coll: Any) -> None:
        self._coll = sync_coll

    async def create_index(self, *args: Any, **kwargs: Any) -> Any:
        return await asyncio.to_thread(self._coll.create_index, *args, **kwargs)

    async def insert_one(self, *args: Any, **kwargs: Any) -> Any:
        return await asyncio.to_thread(self._coll.insert_one, *args, **kwargs)

    async def find_one(self, *args: Any, **kwargs: Any) -> Any:
        return await asyncio.to_thread(self._coll.find_one, *args, **kwargs)

    async def update_one(self, *args: Any, **kwargs: Any) -> Any:
        return await asyncio.to_thread(self._coll.update_one, *args, **kwargs)

    async def count_documents(self, *args: Any, **kwargs: Any) -> int:
        return int(await asyncio.to_thread(self._coll.count_documents, *args, **kwargs))

    async def find_list(
        self,
        filter_doc: dict[str, Any],
        *,
        projection: dict[str, Any] | None = None,
        sort: list[tuple[str, int]] | None = None,
        skip: int = 0,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        def _query() -> list[dict[str, Any]]:
            cursor = self._coll.find(filter_doc, projection)
            if sort:
                cursor = cursor.sort(sort)
            if skip:
                cursor = cursor.skip(skip)
            if limit:
                cursor = cursor.limit(limit)
            return list(cursor)

        return await asyncio.to_thread(_query)


class _SyncDbAsyncAdapter:
    def __init__(self, sync_db: Any) -> None:
        self._db = sync_db

    def __getitem__(self, name: str) -> _SyncCollectionAsyncAdapter:
        return _SyncCollectionAsyncAdapter(self._db[name])

    async def command(self, *args: Any, **kwargs: Any) -> Any:
        return await asyncio.to_thread(self._db.command, *args, **kwargs)


class MongoManager:
    """Manages async MongoDB Atlas/local client connection and index setup safely."""

    def __init__(
        self,
        uri: str | None = None,
        db_name: str | None = None,
        mongodb_settings: dict[str, Any] | None = None,
    ) -> None:
        cfg = mongodb_settings or get_mongodb_settings()
        env_uri = os.getenv("MONGODB_URI", "").strip()
        self._uri = (uri if uri is not None else env_uri).strip()
        self.db_name = str(
            db_name or os.getenv("MONGODB_DB_NAME", "").strip() or cfg.get("database_name", "urban_heat_intelligence")
        ).strip()
        self.server_selection_timeout_ms = int(cfg.get("server_selection_timeout_ms", 5000))
        self.connect_timeout_ms = int(cfg.get("connect_timeout_ms", 5000))
        self.audit_retention_days = max(1, int(cfg.get("audit_retention_days", 90)))
        self.audit_auto_expire_enabled = bool(cfg.get("audit_auto_expire_enabled", False))

        self.logger = setup_logging("urban_heat_intelligence.mongodb")
        self._client: Any = None
        self._db: Any = None
        self._is_native_async: bool = False
        self._connected: bool = False
        self._last_error_category: str | None = None
        self._last_error_message: str | None = None
        self._indexes_ensured: bool = False

    @property
    def is_configured(self) -> bool:
        return bool(self._uri)

    @property
    def is_connected(self) -> bool:
        return self._connected and self._db is not None

    def set_test_database(self, db: Any, *, db_name: str | None = None) -> None:
        """Attach an isolated mock/test database object directly without network I/O."""
        if not self._uri:
            self._uri = "mongodb://test-fixture-isolated"
        if db_name:
            self.db_name = db_name
        self._db = db
        self._connected = True
        self._last_error_category = None
        self._last_error_message = None

    async def connect(self) -> bool:
        """Initialize MongoDB client, verify connectivity with ping, and ensure indexes."""
        if not self._uri:
            self._connected = False
            self._last_error_category = "not_configured"
            self._last_error_message = (
                "MONGODB_URI is not configured in .env; operational database features are disabled."
            )
            self.logger.info(self._last_error_message)
            return False

        try:
            pymongo_mod = importlib.import_module("pymongo")
        except ImportError as exc:
            self._connected = False
            self._last_error_category = "driver_missing"
            self._last_error_message = f"PyMongo package is unavailable: {exc}"
            self.logger.warning(self._last_error_message)
            return False

        try:
            if hasattr(pymongo_mod, "AsyncMongoClient"):
                self._is_native_async = True
                self._client = pymongo_mod.AsyncMongoClient(
                    self._uri,
                    serverSelectionTimeoutMS=self.server_selection_timeout_ms,
                    connectTimeoutMS=self.connect_timeout_ms,
                )
                self._db = self._client[self.db_name]
            else:
                self._is_native_async = False
                sync_client = pymongo_mod.MongoClient(
                    self._uri,
                    serverSelectionTimeoutMS=self.server_selection_timeout_ms,
                    connectTimeoutMS=self.connect_timeout_ms,
                )
                self._client = sync_client
                self._db = _SyncDbAsyncAdapter(sync_client[self.db_name])

            await self._db.command("ping")
            await self.ensure_indexes()
            self._connected = True
            self._last_error_category = None
            self._last_error_message = None
            self.logger.info("Connected to MongoDB database '%s'.", self.db_name)
            return True
        except Exception as exc:
            category = _classify_mongo_error(exc)
            self._connected = False
            self._last_error_category = category
            if category == "invalid_uri_encoding":
                self._last_error_message = (
                    "MongoDB connection failed (invalid_uri_encoding). Special characters "
                    "(such as '@', ':', '/', '#', '?') in the username or password must be "
                    "percent-encoded (RFC 3986 / urllib.parse.quote_plus)."
                )
            else:
                self._last_error_message = (
                    f"MongoDB connection failed ({category}). Check MONGODB_URI, Atlas IP allowlist, and network connectivity."
                )
            self.logger.warning(self._last_error_message)
            await self.close()
            return False

    async def ping(self) -> bool:
        """Verify live MongoDB responsiveness."""
        if not self.is_configured:
            self._connected = False
            self._last_error_category = "not_configured"
            return False
        if self._db is None:
            return await self.connect()
        try:
            await self._db.command("ping")
            self._connected = True
            self._last_error_category = None
            self._last_error_message = None
            return True
        except Exception as exc:
            self._connected = False
            self._last_error_category = _classify_mongo_error(exc)
            self._last_error_message = (
                f"MongoDB health ping failed ({self._last_error_category})."
            )
            return False

    async def ensure_indexes(self) -> None:
        """Create required indexes on `users` and `audit_logs` collections cleanly."""
        if self._db is None:
            return
        users = self._db["users"]
        audit_logs = self._db["audit_logs"]

        await users.create_index([("email", 1)], unique=True, name="uniq_users_email")
        await users.create_index([("role", 1)], name="idx_users_role")
        await users.create_index([("created_at", -1)], name="idx_users_created_at")
        await users.create_index([("account_status", 1)], name="idx_users_account_status")

        await audit_logs.create_index([("user_id", 1)], name="idx_audit_user_id")
        await audit_logs.create_index([("action", 1)], name="idx_audit_action")
        await audit_logs.create_index([("timestamp", -1)], name="idx_audit_timestamp")
        if self.audit_auto_expire_enabled:
            await audit_logs.create_index(
                [("timestamp", 1)],
                expireAfterSeconds=self.audit_retention_days * 86400,
                name="ttl_audit_retention",
            )
        self._indexes_ensured = True

    def get_database(self) -> Any:
        """Return active async database handle or raise DatabaseUnavailableError."""
        if not self.is_configured:
            raise DatabaseUnavailableError(
                "MongoDB is not configured (MONGODB_URI missing in .env).",
                error_category="not_configured",
            )
        if not self._connected or self._db is None:
            raise DatabaseUnavailableError(
                self._last_error_message or "MongoDB database connection is currently unavailable.",
                error_category=self._last_error_category or "unavailable",
            )
        return self._db

    async def close(self) -> None:
        """Cleanly close the MongoDB client on shutdown."""
        if self._client is not None:
            try:
                close_res = self._client.close()
                if asyncio.iscoroutine(close_res):
                    await close_res
            except Exception:
                pass
        self._client = None
        self._db = None
        self._connected = False

    def status_summary(self) -> dict[str, Any]:
        """Return secret-free MongoDB availability metadata for /api/system/status."""
        if not self.is_configured:
            return {
                "configured": False,
                "status": "not_configured",
                "database_name": self.db_name,
                "error_category": "not_configured",
                "indexes_ready": False,
                "message": "MONGODB_URI is not configured in local .env.",
            }
        return {
            "configured": True,
            "status": "connected" if self._connected else "unavailable",
            "database_name": self.db_name,
            "error_category": None if self._connected else (self._last_error_category or "unavailable"),
            "indexes_ready": self._indexes_ensured,
            "audit_retention_days": self.audit_retention_days,
            "audit_auto_expire_enabled": self.audit_auto_expire_enabled,
            "message": (
                f"Connected to MongoDB database '{self.db_name}'."
                if self._connected
                else (self._last_error_message or "MongoDB is currently unreachable.")
            ),
        }
