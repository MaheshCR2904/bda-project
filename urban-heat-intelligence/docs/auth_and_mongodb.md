# MongoDB Operational Database & Authentication Architecture (Phase B)

## 1. Role in Hybrid Big Data Architecture

MongoDB serves strictly as the **operational application database**. It complements—and never replaces—Hadoop HDFS and Apache Spark:

- **Hadoop HDFS (`/user/urban_heat_intelligence/`):** Large raw GeoTIFF/HDF/NetCDF rasters, tiled/merged OpenStreetMap JSON extracts (`453 MB`), and distributed Parquet outputs.
- **Apache Spark / GeoPandas / Rasterio:** Spatial analytics, quality checks, population exposure, HII v1.0, and CPS v1.0 processing.
- **MongoDB (`urban_heat_intelligence`):** User accounts, Argon2id credentials, revocable refresh session families, RBAC roles, and sanitized security audit logs.

## 2. Prioritized Collections & Indexes

Implemented in `backend/app/db/mongo.py` and `backend/app/db/repositories.py`:

### `users`
- `email`: unique normalized lowercase index (`uniq_users_email`)
- `role`: index (`idx_users_role`) — `standard_user` | `analyst` | `admin`
- `created_at`: descending index (`idx_users_created_at`)
- `account_status`: index (`idx_users_account_status`) — `active` | `deactivated`
- Stores Argon2id `password_hash`, `organization`, `job_title`, `dashboard_preferences`, and SHA-256 hashed rotating `sessions` (`jti`, `family_id`, `expires_at`, `rotated_at`, `revoked_at`). Never returned by public/profile APIs.

### `audit_logs`
- `user_id`: index (`idx_audit_user_id`)
- `action`: index (`idx_audit_action`)
- `timestamp`: descending index (`idx_audit_timestamp`)
- Optional retention TTL index (`ttl_audit_retention`, `audit_retention_days: 90`) disabled by default (`audit_auto_expire_enabled: false`) so records are never deleted unexpectedly.

## 3. Authentication & Security Flow

- **Password Hashing:** Argon2id (`argon2-cffi`, `Type.ID`). Plaintext passwords and hashes are never logged or returned.
- **Access Token:** Short-lived JWT (default `15` minutes, HS256 with `JWT_SECRET_KEY >= 32` chars, validated `iss`, `aud`, `exp`, `iat`, `type="access"`), held **in frontend memory only** (`frontend/src/api/client.ts`), never `localStorage` or `sessionStorage`.
- **Refresh Token & Rotation:** Signed refresh JWT stored exclusively in an `HttpOnly`, `SameSite=Lax`, `Secure`-in-production cookie scoped to `/api/auth`. Every refresh checks a matching double-submit `X-CSRF-Token` header, rotates `jti`, and revokes the entire session family if reuse of a prior token is detected.

## 4. Role-Based Access Control (RBAC)

| Permission | `standard_user` | `analyst` | `admin` |
|---|---|---|---|
| Public Read-Only GIS & Map Views | Yes | Yes | Yes |
| Manage Own Profile & Preferences (`GET/PATCH /api/auth/me`) | Yes | Yes | Yes |
| Change Own Password (`POST /api/auth/change-password`) | Yes | Yes | Yes |
| Analyst Workspace (`GET /api/analyst/workspace-summary`) | 403 | Yes | Yes |
| User Directory & Role/Status Updates (`/api/admin/users*`) | 403 | 403 | Yes |
| Security Audit Logs (`GET /api/admin/audit-logs`) | 403 | 403 | Yes |

Public registration (`/api/auth/register`) always assigns `standard_user`. Users cannot alter `role`, `email`, or `account_status` via `/api/auth/me`.

## 5. MongoDB Atlas Setup (Without Exposing Secrets)

1. Copy `.env.example` to `.env` (never commit `.env`):
   ```powershell
   Copy-Item .env.example .env
   ```
2. In MongoDB Atlas, create a cluster and database user with read/write privileges limited to the `urban_heat_intelligence` database, and allowlist your development IP / WSL2 NAT egress IP.
3. Generate a strong JWT secret (>= 32 random bytes), e.g.:
   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```
4. Populate local `.env` with `MONGODB_URI`, `MONGODB_DB_NAME=urban_heat_intelligence`, and `JWT_SECRET_KEY`.
5. Start the WSL2 backend (`bash scripts/start_backend_wsl.sh`) and verify MongoDB connectivity on `/system-status` or `GET /api/system/status`.
