# System Architecture — Customer Support & Ticket Management API

This document explains the internal design, request lifecycle, database guarantees, provider abstractions, and performance decisions behind **`v1.1.0`**.

---

## 1. High-Level Deployment & Runtime Topology

```mermaid
flowchart LR
    Client["Web / Mobile Client\nSwagger /docs"] --> CF["Cloudflare Edge\nHTTPS · DDoS · CF-Connecting-IP"]
    CF --> API["FastAPI (Uvicorn × 2)\nCORS → Logging → SlowAPI"]

    API -->|asyncpg| DB[("PostgreSQL 17\nLocal Docker / Supabase Pooler :5432")]
    API -->|StorageProvider| Storage["MinIO (S3) / Supabase Storage\n.webp compressed attachments"]
    API -->|BackgroundTasks\nEmailProvider| Email["Mailpit SMTP / Brevo v3 API\nOTPs · Invites · Resets"]
```

- **No Nginx required:** TLS termination, edge protection, and client IP headers are handled at the Cloudflare edge, which forwards requests to Uvicorn on Railway using its dynamic `${PORT}`.
- **Local and production parity:** Automated tests and local development use isolated local Docker services. Production provider choices are controlled through environment variables.

## 2. Request Pipeline & Middleware Order

In FastAPI/Starlette, the **last middleware added executes first** on an incoming request. The stack is ordered deliberately:

1. **`CORSMiddleware` (outermost):** Reads explicit `CORS_ORIGINS` from `.env`, with `allow_credentials=True` and `expose_headers=["X-Request-ID"]`. Being outermost ensures that `429 Too Many Requests` and `500 Internal Server Error` responses carry valid CORS headers for browser clients.
2. **Request logging middleware:** Assigns or reuses `X-Request-ID`, extracts the client IP (`CF-Connecting-IP` → `X-Forwarded-For` → socket host), measures `duration_ms`, and emits one structured line per request (`INFO` for `2xx`/`3xx`, `WARNING` for `4xx`, and `ERROR` with traceback for `5xx`). Noise routes (`/health`, `/docs`, `/redoc`, `/openapi.json`) and duplicate `uvicorn.access` logs are suppressed.
3. **`slowapi` rate limiter:** Applies in-memory per-worker limits to sensitive authentication endpoints: `5/minute` for registration, password reset, and account deletion; `10/minute` for login and email verification. It returns a JSON `429` response when a limit is exceeded.

## 3. Clean Architecture & Provider Abstractions

External I/O backends sit behind abstract base classes so business logic does not depend on a specific vendor SDK:

```text
services/
├── storage/
│   ├── base.py               # StorageProvider ABC (init, health, upload, signed URL, delete)
│   ├── minio_provider.py     # Dual-client MinIO S3 (internal upload + public presigned URL)
│   └── supabase_provider.py  # Supabase Storage REST API via httpx
└── email/
    ├── base.py               # EmailProvider ABC (send_email)
    ├── smtp_provider.py      # Mailpit / standard SMTP
    └── brevo_provider.py     # Brevo v3 transactional HTTP API via httpx
```

- **Storage pipeline:** Validates MIME types (`jpeg`, `png`, `webp`), enforces a 5 MB limit and a maximum of two images per upload, normalizes EXIF orientation, resizes images to a maximum of 1600 px, and compresses them to WebP (`quality=82`) inside `asyncio.to_thread(...)` to keep the event loop non-blocking. If a second upload fails, the first object is rolled back.
- **Database strategy:** Uses `postgresql+asyncpg://` at runtime (`pool_pre_ping=True`, `expire_on_commit=False`). Alembic converts the URL to synchronous `postgresql://` for DDL migrations. Supabase **Session Pooler (port `5432`)** is used for IPv4 compatibility and prepared-statement support without extra `asyncpg` configuration.

## 4. Unified Authentication Staging & Account Lifecycle

A single `email_verifications` staging table powers all OTP-verified flows, guarded by a PostgreSQL check constraint on `purpose`:

| Purpose | Trigger endpoint | Behavior on verification |
| :--- | :--- | :--- |
| `REGISTER_CUSTOMER` | `POST /api/v1/auth/register` | Creates a customer, atomically deletes the staging row, and issues a JWT. |
| `AGENT_INVITE` | `POST /api/v1/auth/admin/agents/invite` | The agent sets a password; the API creates the agent account and deletes the staging row. |
| `RESET_PASSWORD` | `POST /api/v1/auth/forgot-password` | Updates the Argon2id hash and returns `200 OK` for unknown emails to prevent account enumeration. |
| `DELETE_ACCOUNT` | `POST /api/v1/auth/me/delete-request` | After OTP confirmation via `DELETE /api/v1/auth/me`, soft-deletes the user, anonymizes PII, and releases the agent's active tickets. |

**Security and data integrity rules:**

- **Cross-purpose guard:** An OTP generated for `RESET_PASSWORD` cannot be replayed for an agent invitation or account deletion.
- **Soft deletion and PII anonymization:** On confirmed deletion, `name` becomes `"Deleted User"`, `email` becomes `deleted_<uuid>@deleted.local`, `password_hash` is randomized, and `is_active` is set to `False`. Historical tickets remain intact for audit, the old JWT is blocked, and the original email can be used to register again.

## 5. Ticket State Machine

```mermaid
stateDiagram-v2
    [*] --> OPEN : Customer creates ticket
    OPEN --> IN_PROGRESS : Agent claims (max 5 active quota)
    IN_PROGRESS --> PROCESSED : Assigned agent uploads proof (.webp)
    PROCESSED --> CLOSED : Admin approves
    PROCESSED --> REOPENED : Admin rejects (proof retained)
    REOPENED --> PROCESSED : Assigned agent re-submits proof
    IN_PROGRESS --> OPEN : Agent deactivated / account deleted
    REOPENED --> OPEN : Agent deactivated / account deleted
    CLOSED --> [*]
```

- **Ownership and IDOR protection:** Customers can view only their own tickets (`404` for another customer's UUID); agents can resolve only tickets assigned to them; admins oversee all tickets, with `closed_at ASC` sorting on `/admin/closed`.
- **Dynamic age metrics:** `days_open` and `assigned_since` are computed at response time from `TIMESTAMPTZ` columns (`created_at`, `assigned_at`) rather than stored as stale integers.

## 6. Database Performance Optimizations

Locust load tests identified N+1 relation fetches and unindexed pool and queue queries. Key optimizations include:

- **Eager loading:** Role-specific `joinedload(...)` query helpers with `.unique()` eliminate redundant database round trips.
- **Composite indexes on `tickets`:**

  | Index | Columns |
  | :--- | :--- |
  | `ix_tickets_pool` | `status`, `assigned_agent_id`, `created_at` |
  | `ix_tickets_agent_queue` | `assigned_agent_id`, `assigned_at` |
  | `ix_tickets_customer_created` | `customer_id`, `created_at` |

- **Before/after optimization run:** After adding `joinedload(...)` query helpers and composite indexes, p95 latency decreased from `150 ms` to `22 ms` (about `85%`), at approximately `55 RPS`.
- **250-user validation run:** With two Uvicorn workers, throughput reached `132.8–133.8 req/s` with a `0%` failure rate.

## 7. Automated Testing & Isolation

- **Database isolation:** `tests/conftest.py` overrides `get_db` with `settings.TEST_DATABASE_URL` (`ticket_test_db`) and creates and drops tables for each test function.
- **Storage isolation:** An autouse fixture redirects uploads to `ticket-attachments-test` and removes uploaded objects after each test.
- **Email interception:** The `captured_emails` fixture monkeypatches `send_otp_email` in both `auth_routes` and `auth_service`, allowing tests to inspect OTPs without SMTP calls.
- **Rate-limiter guard:** `limiter.enabled = False` in `conftest.py` prevents false `429` failures across shared `testserver` requests.