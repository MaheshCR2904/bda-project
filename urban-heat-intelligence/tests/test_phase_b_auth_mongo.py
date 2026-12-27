"""Phase B tests: MongoDB integration, Argon2id auth, JWT rotation, RBAC, and audit logs."""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from bson import ObjectId

from backend.app.auth.security import (
    AuthConfigurationError,
    AuthTokenService,
    hash_password,
    verify_password,
)
from backend.app.db.mongo import MongoManager
from backend.app.main import create_app
from config.loader import get_auth_settings, get_settings

TEST_JWT_SECRET = "TEST_FIXTURE_ONLY_JWT_SECRET_KEY_MIN_32_CHARS_LONG_2026"


class _FakeCursor:
    def __init__(self, docs: list[dict[str, Any]], projection: dict[str, Any] | None = None) -> None:
        self._docs = docs
        self._projection = projection

    def sort(self, sort_spec: list[tuple[str, int]]) -> "_FakeCursor":
        for field, direction in reversed(sort_spec):
            self._docs.sort(
                key=lambda d: d.get(field) or datetime.min.replace(tzinfo=timezone.utc),
                reverse=(direction < 0),
            )
        return self

    def skip(self, offset: int) -> "_FakeCursor":
        self._docs = self._docs[offset:]
        return self

    def limit(self, count: int) -> "_FakeCursor":
        self._docs = self._docs[:count]
        return self

    async def to_list(self, length: int = 100) -> list[dict[str, Any]]:
        out = []
        for doc in self._docs[:length]:
            cloned = copy.deepcopy(doc)
            if self._projection:
                for k, flag in self._projection.items():
                    if flag == 0:
                        cloned.pop(k, None)
            out.append(cloned)
        return out


class _FakeCollection:
    def __init__(self, name: str) -> None:
        self.name = name
        self.docs: list[dict[str, Any]] = []
        self.indexes: list[dict[str, Any]] = []

    async def create_index(self, keys: list[tuple[str, int]], **kwargs: Any) -> str:
        name = str(kwargs.get("name", f"idx_{len(self.indexes)}"))
        self.indexes.append({"keys": keys, **kwargs})
        return name

    @staticmethod
    def _matches(doc: dict[str, Any], filt: dict[str, Any]) -> bool:
        for k, v in filt.items():
            if doc.get(k) != v:
                return False
        return True

    async def find_one(self, filt: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs:
            if self._matches(doc, filt):
                return copy.deepcopy(doc)
        return None

    async def insert_one(self, doc: dict[str, Any]) -> SimpleNamespace:
        # Enforce unique email constraint cleanly like MongoDB uniq_users_email.
        if self.name == "users":
            for existing in self.docs:
                if existing.get("email") == doc.get("email"):
                    raise RuntimeError("E11000 duplicate key error collection: users index: uniq_users_email")
        stored = copy.deepcopy(doc)
        stored.setdefault("_id", ObjectId())
        self.docs.append(stored)
        return SimpleNamespace(inserted_id=stored["_id"])

    async def update_one(self, filt: dict[str, Any], update: dict[str, Any]) -> SimpleNamespace:
        for idx, doc in enumerate(self.docs):
            if self._matches(doc, filt):
                if "$set" in update:
                    for k, v in update["$set"].items():
                        self.docs[idx][k] = copy.deepcopy(v)
                return SimpleNamespace(modified_count=1)
        return SimpleNamespace(modified_count=0)

    async def count_documents(self, filt: dict[str, Any]) -> int:
        return sum(1 for d in self.docs if self._matches(d, filt))

    def find(self, filt: dict[str, Any], projection: dict[str, Any] | None = None) -> _FakeCursor:
        matched = [copy.deepcopy(d) for d in self.docs if self._matches(d, filt)]
        return _FakeCursor(matched, projection=projection)


class _FakeDatabase:
    def __init__(self) -> None:
        self._collections: dict[str, _FakeCollection] = {
            "users": _FakeCollection("users"),
            "audit_logs": _FakeCollection("audit_logs"),
        }

    def __getitem__(self, name: str) -> _FakeCollection:
        return self._collections.setdefault(name, _FakeCollection(name))

    async def command(self, cmd: str) -> dict[str, Any]:
        if cmd == "ping":
            return {"ok": 1}
        raise ValueError(f"Unsupported command: {cmd}")


def _build_test_app() -> tuple[Any, _FakeDatabase, MongoManager, AuthTokenService]:
    fake_db = _FakeDatabase()
    manager = MongoManager(uri="mongodb://isolated-test-fixture", db_name="urban_heat_test")
    manager.set_test_database(fake_db, db_name="urban_heat_test")
    settings = copy.deepcopy(get_settings())
    token_svc = AuthTokenService(
        auth_settings=get_auth_settings(),
        environment="development",
        secret_key=TEST_JWT_SECRET,
    )
    app = create_app(
        custom_settings=settings,
        mongo_manager=manager,
        token_service=token_svc,
    )
    return app, fake_db, manager, token_svc


def test_argon2id_hashing_and_jwt_secret_guard() -> None:
    """Verify Argon2id digests, wrong-password rejection, and missing JWT secret enforcement."""
    digest = hash_password("StrongPass#2026")
    assert digest.startswith("$argon2id$")
    assert verify_password("StrongPass#2026", digest) is True
    assert verify_password("WrongPass#2026", digest) is False

    unconfigured_svc = AuthTokenService(auth_settings={}, environment="development", secret_key="")
    assert unconfigured_svc.is_configured is False
    with pytest.raises(AuthConfigurationError):
        unconfigured_svc.create_access_token(user_id="abc", role="standard_user")


@pytest.mark.anyio
async def test_mongodb_unconfigured_or_unavailable_does_not_crash_app(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify graceful 503 on auth and clean status reporting when MongoDB is unconfigured or offline."""
    monkeypatch.setenv("MONGODB_URI", "")
    monkeypatch.setenv("JWT_SECRET_KEY", "")
    monkeypatch.setattr(
        "backend.app.system_diagnostics.HDFSClient.is_namenode_reachable",
        lambda *_a, **_kw: False,
    )

    app = create_app(
        mongo_manager=MongoManager(uri="", db_name="urban_heat_test"),
        token_service=AuthTokenService(auth_settings={}, environment="development", secret_key=""),
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        health = await client.get("/api/health")
        assert health.status_code == 200

        sys_stat = await client.get("/api/system/status?city=bengaluru")
        assert sys_stat.status_code == 200
        mongo_info = sys_stat.json()["infrastructure"]["mongodb"]
        assert mongo_info["configured"] is False
        assert mongo_info["status"] == "not_configured"

        reg = await client.post(
            "/api/auth/register",
            json={
                "full_name": "Test User",
                "email": "test@example.edu",
                "password": "StrongPass#2026",
            },
        )
        assert reg.status_code == 503


@pytest.mark.anyio
async def test_full_auth_lifecycle_rotation_reuse_detection_and_rbac() -> None:
    """Test registration, Argon2id storage, login, CSRF/refresh rotation, reuse revocation, profile, password change, and RBAC."""
    app, fake_db, manager, _ = _build_test_app()
    await manager.ensure_indexes()

    assert {idx["name"] for idx in fake_db["users"].indexes} >= {
        "uniq_users_email",
        "idx_users_role",
        "idx_users_created_at",
        "idx_users_account_status",
    }
    assert {idx["name"] for idx in fake_db["audit_logs"].indexes} >= {
        "idx_audit_user_id",
        "idx_audit_action",
        "idx_audit_timestamp",
    }

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1) Weak password rejected cleanly
        weak = await client.post(
            "/api/auth/register",
            json={"full_name": "Alice", "email": "alice@example.edu", "password": "weak"},
        )
        assert weak.status_code == 422

        # 2) Valid registration normalizes email and assigns standard_user only
        reg = await client.post(
            "/api/auth/register",
            json={
                "full_name": "Alice Researcher",
                "email": "  Alice@Example.EDU  ",
                "password": "StrongPass#2026",
                "organization": "Bengaluru Lab",
            },
        )
        assert reg.status_code == 201
        reg_body = reg.json()
        assert reg_body["user"]["email"] == "alice@example.edu"
        assert reg_body["user"]["role"] == "standard_user"
        assert "password_hash" not in reg_body["user"]
        assert "sessions" not in reg_body["user"]
        alice_id = reg_body["user"]["id"]
        alice_token = reg_body["access_token"]
        csrf_1 = reg_body["csrf_token"]
        refresh_cookie_1 = client.cookies.get("uhi_refresh_token")
        assert refresh_cookie_1

        # Verify stored password in fake MongoDB is Argon2id hashed, not plaintext
        stored_alice = await fake_db["users"].find_one({"email": "alice@example.edu"})
        assert stored_alice is not None
        assert stored_alice["password_hash"].startswith("$argon2id$")

        # 3) Duplicate registration rejected (case-insensitive)
        dup = await client.post(
            "/api/auth/register",
            json={
                "full_name": "Alice Clone",
                "email": "ALICE@example.edu",
                "password": "StrongPass#2026",
            },
        )
        assert dup.status_code == 409

        # 4) Generic login error prevents email enumeration
        bad_email = await client.post(
            "/api/auth/login",
            json={"email": "nobody@example.edu", "password": "WrongPass#2026"},
        )
        bad_pw = await client.post(
            "/api/auth/login",
            json={"email": "alice@example.edu", "password": "WrongPass#2026"},
        )
        assert bad_email.status_code == 401
        assert bad_pw.status_code == 401
        assert bad_email.json()["detail"] == bad_pw.json()["detail"]

        # 5) Profile retrieval + update restriction against role/email tampering
        me = await client.get(
            "/api/auth/me", headers={"Authorization": f"Bearer {alice_token}"}
        )
        assert me.status_code == 200
        assert me.json()["user"]["email"] == "alice@example.edu"

        tamper_role = await client.patch(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {alice_token}"},
            json={"role": "admin"},
        )
        assert tamper_role.status_code == 422

        upd = await client.patch(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {alice_token}"},
            json={"full_name": "Alice Senior Researcher", "job_title": "GIS Fellow"},
        )
        assert upd.status_code == 200
        assert upd.json()["user"]["full_name"] == "Alice Senior Researcher"
        assert upd.json()["user"]["role"] == "standard_user"

        # 6) Standard User denied Analyst & Admin routes (403)
        assert (
            await client.get(
                "/api/analyst/workspace-summary",
                headers={"Authorization": f"Bearer {alice_token}"},
            )
        ).status_code == 403
        assert (
            await client.get(
                "/api/admin/users",
                headers={"Authorization": f"Bearer {alice_token}"},
            )
        ).status_code == 403

        # 7) Refresh rotation requires CSRF and detects reuse of stale refresh token
        no_csrf = await client.post("/api/auth/refresh")
        assert no_csrf.status_code == 403

        ref_ok = await client.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf_1})
        assert ref_ok.status_code == 200
        csrf_2 = ref_ok.json()["csrf_token"]
        refresh_cookie_2 = client.cookies.get("uhi_refresh_token")
        assert refresh_cookie_2 and refresh_cookie_2 != refresh_cookie_1

        # Replay OLD rotated refresh_cookie_1 -> reuse detected, entire family revoked!
        replay_client = httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
            cookies={"uhi_refresh_token": refresh_cookie_1, "uhi_csrf_token": csrf_2},
        )
        async with replay_client:
            reuse_resp = await replay_client.post(
                "/api/auth/refresh", headers={"X-CSRF-Token": csrf_2}
            )
            assert reuse_resp.status_code == 401
            assert "reuse detected" in reuse_resp.json()["detail"].lower()

        # Newer refresh_cookie_2 in the same compromised family must now ALSO be rejected!
        revoked_after_reuse = await client.post(
            "/api/auth/refresh", headers={"X-CSRF-Token": csrf_2}
        )
        assert revoked_after_reuse.status_code == 401

        # 8) Re-login cleanly, change password, verify old sessions revoked & new password works
        login_res = await client.post(
            "/api/auth/login",
            json={"email": "alice@example.edu", "password": "StrongPass#2026"},
        )
        assert login_res.status_code == 200
        tok2 = login_res.json()["access_token"]
        csrf_pw = login_res.json()["csrf_token"]

        wrong_cpw = await client.post(
            "/api/auth/change-password",
            headers={"Authorization": f"Bearer {tok2}"},
            json={"current_password": "Wrong#Pass1", "new_password": "NewStrongPass#2027"},
        )
        assert wrong_cpw.status_code == 400

        cpw = await client.post(
            "/api/auth/change-password",
            headers={"Authorization": f"Bearer {tok2}"},
            json={"current_password": "StrongPass#2026", "new_password": "NewStrongPass#2027"},
        )
        assert cpw.status_code == 200

        old_pw_login = await client.post(
            "/api/auth/login",
            json={"email": "alice@example.edu", "password": "StrongPass#2026"},
        )
        assert old_pw_login.status_code == 401

        new_pw_login = await client.post(
            "/api/auth/login",
            json={"email": "alice@example.edu", "password": "NewStrongPass#2027"},
        )
        assert new_pw_login.status_code == 200
        csrf_out = new_pw_login.json()["csrf_token"]
        pre_logout_refresh = client.cookies.get("uhi_refresh_token")
        assert pre_logout_refresh
        logout_res = await client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_out})
        assert logout_res.status_code == 200
        after_logout = await client.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf_out})
        assert after_logout.status_code in {401, 403}

        # Replaying the pre-logout refresh + CSRF cookie pair must fail with 401
        # because server-side logout revoked the token family.
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
            cookies={"uhi_refresh_token": pre_logout_refresh, "uhi_csrf_token": csrf_out},
        ) as replay_client:
            revoked_resp = await replay_client.post(
                "/api/auth/refresh",
                headers={"X-CSRF-Token": csrf_out},
            )
            assert revoked_resp.status_code == 401

        # 9) Seed an admin user directly in isolated DB to test Admin RBAC & Audit Logs
        admin_oid = ObjectId()
        await fake_db["users"].insert_one(
            {
                "_id": admin_oid,
                "full_name": "Root Admin",
                "email": "admin@example.edu",
                "password_hash": hash_password("AdminPass#2026"),
                "role": "admin",
                "account_status": "active",
                "sessions": [],
                "revoked_families": [],
                "created_at": datetime.now(timezone.utc),
                "updated_at": datetime.now(timezone.utc),
            }
        )
        admin_login = await client.post(
            "/api/auth/login",
            json={"email": "admin@example.edu", "password": "AdminPass#2026"},
        )
        assert admin_login.status_code == 200
        admin_tok = admin_login.json()["access_token"]

        # Promote Alice to analyst
        promote = await client.patch(
            f"/api/admin/users/{alice_id}/role",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"role": "analyst"},
        )
        assert promote.status_code == 200
        assert promote.json()["user"]["role"] == "analyst"

        alice_analyst_login = await client.post(
            "/api/auth/login",
            json={"email": "alice@example.edu", "password": "NewStrongPass#2027"},
        )
        alice_analyst_tok = alice_analyst_login.json()["access_token"]
        assert (
            await client.get(
                "/api/analyst/workspace-summary",
                headers={"Authorization": f"Bearer {alice_analyst_tok}"},
            )
        ).status_code == 200
        assert (
            await client.get(
                "/api/admin/users",
                headers={"Authorization": f"Bearer {alice_analyst_tok}"},
            )
        ).status_code == 403

        # Deactivate Alice -> active JWT rejected immediately with 403
        deact = await client.patch(
            f"/api/admin/users/{alice_id}/status",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"account_status": "deactivated"},
        )
        assert deact.status_code == 200
        assert (
            await client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {alice_analyst_tok}"},
            )
        ).status_code == 403

        # Admin audit logs contain key events & ZERO password/token leaks
        audit_resp = await client.get(
            "/api/admin/audit-logs",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        assert audit_resp.status_code == 200
        events = audit_resp.json()["events"]
        actions = {e["action"] for e in events}
        assert {
            "register",
            "login_success",
            "login_failed",
            "refresh_reuse_detected",
            "password_change",
            "logout",
            "role_change",
            "account_deactivated",
        } <= actions

        raw_dump = str(events)
        assert "StrongPass#2026" not in raw_dump
        assert "NewStrongPass#2027" not in raw_dump
        assert "$argon2id$" not in raw_dump
        assert TEST_JWT_SECRET not in raw_dump


@pytest.mark.anyio
async def test_phase_b_preserves_real_data_gates_and_works_without_satellite_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Confirm auth works without EO credentials and connected MongoDB never unlocks fake data."""
    for env_var in (
        "USGS_EROS_USERNAME",
        "USGS_EROS_TOKEN",
        "NASA_EARTHDATA_TOKEN",
        "CDS_API_KEY",
    ):
        monkeypatch.delenv(env_var, raising=False)

    app, _fake_db, _manager, _svc = _build_test_app()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1) Registration succeeds independently of Landsat/MODIS/ERA5 credentials
        reg = await client.post(
            "/api/auth/register",
            json={
                "full_name": "Gate Verifier",
                "email": "gate.verifier@example.edu",
                "password": "GatePass#2026",
            },
        )
        assert reg.status_code == 201
        token = reg.json()["access_token"]
        auth_headers = {"Authorization": f"Bearer {token}"}
        assert (await client.get("/api/auth/me", headers=auth_headers)).status_code == 200

        # 2) Connected MongoDB does NOT mark processing complete or unlock blocked analytics
        for url in (
            "/api/analytics/status?city=bengaluru",
            "/api/cooling/status?city=bengaluru",
        ):
            res = await client.get(url, headers=auth_headers)
            assert res.status_code == 200
            body = res.json()
            assert body["status"] == "blocked"
            assert body["ready"] is False
            assert "landsat" in str(body["blockers"]).lower()
            # Standalone validated WorldPop & OSM remain preserved, distinct from heat exposure
            assert set(body["validated_sources"]) == {"openstreetmap", "worldpop"}

        analytics_status = (await client.get("/api/analytics/status?city=bengaluru")).json()
        assert analytics_status["exposure_available"] is False
        assert analytics_status["inequality_available"] is False

        for url in (
            "/api/analytics/exposure?city=bengaluru",
            "/api/analytics/inequality?city=bengaluru",
            "/api/cooling/priority?city=bengaluru",
            "/api/cooling/priority/summary?city=bengaluru",
            "/api/cooling/recommendations?city=bengaluru",
        ):
            res = await client.get(url, headers=auth_headers)
            assert res.status_code == 200
            body = res.json()
            assert body["status"] == "blocked"
            assert body["results_available"] is False
            assert body.get("report") is None
            assert body.get("summary") is None
            assert body.get("results", []) == []

        # 3) System status separates MongoDB state, dataset availability, validation & processing
        sys_res = await client.get("/api/system/status?city=bengaluru", headers=auth_headers)
        assert sys_res.status_code == 200
        sys_body = sys_res.json()
        assert sys_body["infrastructure"]["mongodb"]["status"] == "connected"
        assert set(sys_body["dataset_registry"]["validated_sources"]) == {
            "openstreetmap",
            "worldpop",
        }
        assert "download_status_counts" in sys_body["dataset_registry"]
        assert "validation_status_counts" in sys_body["dataset_registry"]

        layers = {layer["layer_id"]: layer for layer in sys_body["layer_availability"]}
        assert layers["pop_exposure"]["status"] == "blocked"
        assert layers["hii"]["status"] == "blocked"
        assert layers["cps"]["status"] == "blocked"
        assert layers["landsat_lst"]["status"] == "unavailable"
        assert layers["modis_lst"]["status"] == "unavailable"


@pytest.mark.anyio
async def test_mongodb_connection_failure_does_not_crash_analytics_or_boundary_endpoints() -> None:
    """Confirm MongoDB outage leaves all public analytics, boundary, and ingestion endpoints intact."""
    failing_manager = MongoManager(uri="mongodb://127.0.0.1:27999", db_name="urban_heat_test")

    async def _simulate_failure() -> bool:
        failing_manager._connected = False
        failing_manager._db = None
        failing_manager._last_error_category = "connection_timeout"
        failing_manager._last_error_message = "Simulated connection timeout for Phase B gate test."
        return False

    failing_manager.connect = _simulate_failure  # type: ignore[method-assign]
    settings = copy.deepcopy(get_settings())
    token_svc = AuthTokenService(
        auth_settings=get_auth_settings(),
        environment="development",
        secret_key=TEST_JWT_SECRET,
    )
    app = create_app(
        custom_settings=settings,
        mongo_manager=failing_manager,
        token_service=token_svc,
    )

    connected = await failing_manager.connect()
    assert connected is False

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Auth returns clean 503 when MongoDB is down
        login_res = await client.post(
            "/api/auth/login",
            json={"email": "user@example.edu", "password": "SomePassword#2026"},
        )
        assert login_res.status_code == 503

        # Existing analytics, cooling, ingestion, boundary, and diagnostics remain 200 OK
        for url in (
            "/api/analytics/status?city=bengaluru",
            "/api/analytics/exposure?city=bengaluru",
            "/api/analytics/inequality?city=bengaluru",
            "/api/cooling/status?city=bengaluru",
            "/api/cooling/priority?city=bengaluru",
            "/api/ingestion/sources?city=bengaluru",
            "/api/geo/boundary?city=bengaluru",
        ):
            res = await client.get(url)
            assert res.status_code == 200, f"Unexpected status for {url}: {res.text}"

        exp_body = (await client.get("/api/analytics/exposure?city=bengaluru")).json()
        assert exp_body["status"] == "blocked"
        assert exp_body["results_available"] is False
        assert exp_body["report"] is None

        sys_res = await client.get("/api/system/status?city=bengaluru")
        assert sys_res.status_code == 200
        mongo_diag = sys_res.json()["infrastructure"]["mongodb"]
        assert mongo_diag["configured"] is True
        assert mongo_diag["status"] == "unavailable"
        assert mongo_diag["error_category"] == "connection_timeout"
