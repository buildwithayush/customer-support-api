# Customer Support & Ticket Management API

> Async-first support ticket backend built with FastAPI, PostgreSQL 17, SQLAlchemy 2.0, and swappable Storage (MinIO / Supabase) & Email (Mailpit / Brevo) providers — deployed on Railway with a live Appsmith multi-role frontend (SupportPulse), OTP-staged authentication, RBAC, atomic ticket workflows, Cloudflare-aware rate limiting, structured request logging, 72 automated CI tests, and Locust load benchmarks.

[![Live API](https://img.shields.io/badge/Live%20API-Online-brightgreen?style=for-the-badge)](https://buildwithayush-support-api.up.railway.app/docs)
[![Swagger Docs](https://img.shields.io/badge/Swagger-Docs-85EA2D?style=for-the-badge&logo=swagger&logoColor=black)](https://buildwithayush-support-api.up.railway.app/docs)
![Supabase](https://img.shields.io/badge/Supabase-3ECF8E?style=for-the-badge&logo=supabase&logoColor=white)
![Brevo](https://img.shields.io/badge/Brevo-0B996E?style=for-the-badge&logo=brevo&logoColor=white)
![Release](https://img.shields.io/badge/release-v1.2.1-0ea5e9?style=flat-square)
![CI](https://github.com/buildwithayush/customer-support-api/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Async-009688?style=flat-square&logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-72%20Pytest%20%7C%20Locust-34d399?style=flat-square)


---

## Live Demo Frontend (Appsmith) — `v1.2.1`

> Interactive multi-role frontend built with **Appsmith**, powered by the live Railway REST API (`v1.2.1`).

[![Launch Live Demo](https://img.shields.io/badge/Launch%20Live%20Demo-SupportPulse-FF6D00?style=for-the-badge&logo=appsmith&logoColor=white)](https://buildwithayush.appsmith.com/app/supportpulse/login-6b31ee35c888f78cc4194c63?environment=production)
&nbsp;
[![View Screenshots](https://img.shields.io/badge/View%20Dashboards%20%26%20Screenshots-Docs-0D1117?style=for-the-badge&logo=github&logoColor=white)](./frontend/screenshots/README.md)

* **Demo Credentials:** Pre-filled on the login screen for quick testing.
* **Full UI Walkthrough:** See [`frontend/screenshots/README.md`](./frontend/screenshots/README.md) for grouped screenshots across Auth, Customer, Agent, and Admin dashboards.


> 🚀 **Explore the live API:** [📘 Swagger API Docs](https://buildwithayush-support-api.up.railway.app/docs) · [💚 API Health Check](https://buildwithayush-support-api.up.railway.app/health)


---

## System Architecture

<p align="center">
  <img src="./architecture.svg" alt="Customer Support Ticket Management API Architecture" width="100%" />
</p>

---

---

## Core Features (`v1.2.1`)

- **Authentication & OTP Staging:** Unified `email_verifications` staging table (`REGISTER_CUSTOMER`, `AGENT_INVITE`, `RESET_PASSWORD`, `DELETE_ACCOUNT`), expiring 6-digit OTP hashes, Argon2id password hashing, and stateless JWT (`HTTPBearer`).
- **Role-Based Access Control (RBAC):** Fine-grained permissions across `customer`, `agent`, and `admin` roles, initial super-admin seeding, and instant `is_active` session revocation.
- **User Lifecycle & Account Deletion:** Admin-driven agent invites, forgot/reset password OTP flows, admin soft-deactivation, and self-service **OTP-verified account deletion** (`DELETE /api/v1/auth/me`) with PII anonymization and automatic release of active agent tickets back to the `OPEN` pool.
- **Ticket Workflow & Integrity:** Full lifecycle (`OPEN` → `IN_PROGRESS` → `PROCESSED` → `CLOSED` / `REOPENED`), optional customer problem screenshots (ignoring empty multipart placeholders in `v1.2.1`), mandatory agent resolution proof, 5-ticket active quota per agent, IDOR protection, and race-safe assignment handling.
- **Swappable Provider Abstractions:**
  - **`StorageProvider`:** MinIO S3 (local/dev/CI) or **Supabase Storage** (production REST API via `httpx`) — with MIME/size validation and Pillow WebP compression.
  - **`EmailProvider`:** Mailpit SMTP (local/dev/CI) or **Brevo v3 HTTP API** (production).
- **Observability & Production Hardening:** Explicit `CORS_ORIGINS` middleware (no wildcard credentials), non-spammy single-line request logging middleware (`X-Request-ID` + `duration_ms`), and Cloudflare-aware (`CF-Connecting-IP`) `slowapi` rate limiting on sensitive auth endpoints.
- **Production Deployment:** Deployed on **Railway** using a lean `--no-dev` Docker image with dynamic `${PORT}`, configurable Uvicorn workers, `/health` check probe, **Supabase** (Postgres Session Pooler + Storage), and **Brevo v3** email API.
- **Live Multi-Role Frontend (Appsmith):** Publicly deployed **SupportPulse** UI covering `Login` (with OTP & Agent Accept Invite modals), `Customer`, `Agent`, and `Admin` dashboards directly on top of the live REST API.
---

## Performance Benchmarks (Locust)

Load tested against isolated local Docker infrastructure (`ticket_test_db` + `ticket-attachments-test`) after eliminating N+1 queries with SQLAlchemy `joinedload`, adding composite indexes on high-traffic fields, and scaling Uvicorn to 2 workers.

| Scenario | Users | Avg Latency | Median Latency | P95 Latency | Throughput | Failure Rate |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **500-User Stress Test (Before)** | 500 | 841.91 ms | 330 ms | 3,400 ms | 200.7 req/s | 0% |
| **500-User Stress Test (After)** | 500 | **374.84 ms** (-55.5%) | **10 ms** (-97.0%) | **2,400 ms** (-29.4%) | **268.4 req/s** (+33.7%) | **0%** |
| **Realistic Load Validation (2 Workers)** | 250 | **31.97 ms** | **7 ms** | **22 ms** | **132.8 req/s** | **0%** |


## Project Structure

```text
.
├── .github/                              # GitHub Actions CI workflows
├── alembic/                              # Database migrations (sync DDL wrapper)
├── load_tests/                           # Locust scenarios & seed/cleanup scripts
├── scripts/                              # Utility & seeding scripts
├── src/
│   └── customer_support_management_api/
│       ├── api/
│       │   └── v1/
│       │       ├── routes/
│       │       │   ├── auth_routes.py    # Auth, OTP, login & account lifecycle routes
│       │       │   └── ticket_routes.py  # Customer, agent & admin ticket routes
│       │       ├── deps.py               # Auth, DB & RBAC dependencies
│       │       └── router.py             # API v1 router aggregation
│       ├── core/                         # Config, async DB, security/JWT, logging, rate limiter
│       ├── models/                       # SQLAlchemy ORM models
│       ├── schemas/                      # Pydantic v2 request/response schemas
│       ├── services/
│       │   ├── email/                    # EmailProvider contract (SMTP / Brevo)
│       │   ├── storage/                  # StorageProvider contract (MinIO / Supabase)
│       │   └── ...                       # Auth, ticket, user, email & storage services
│       ├── __init__.py
│       └── main.py                       # FastAPI entrypoint, middleware stack & lifespan
├── tests/                                # Pytest-asyncio suite (auth, tickets, RBAC, deletion)
├── .env.example                          # Documented environment variables template
├── alembic.ini                           # Alembic configuration
├── ARCHITECTURE.md                       # Detailed system design & Mermaid diagrams
├── architecture.svg                      # High-level system architecture diagram
├── compose.yml                           # API, PostgreSQL 17, MinIO & Mailpit stack
├── Dockerfile                            # Lean production build (Railway dynamic PORT)
├── pyproject.toml                        # Dependencies & pytest config
└── uv.lock                               # Locked dependency versions

```

## Quickstart (Local Docker)

1. **Clone & configure environment**
   ```bash
   cp .env.example .env
   ```

2. **Start the full stack**
   ```bash
   docker compose up --build -d
   ```

3. **Apply database migrations**
   ```bash
   docker compose exec api uv run alembic upgrade head
   ```

### Switching Providers (`.env`)

Set the provider values in `.env` for your environment:

| Concern | Local / Dev / CI | Production |
| :--- | :--- | :--- |
| **Database** | Local PostgreSQL 17 (`ticket_db`) | Supabase Session Pooler (port `5432`) |
| **Storage** | `STORAGE_PROVIDER=minio` | `STORAGE_PROVIDER=supabase` |
| **Email** | `EMAIL_PROVIDER=smtp` (Mailpit) | `EMAIL_PROVIDER=brevo` (v3 HTTP API) |

### Local Service Ports
| Service | URL |
| :--- | :--- |
| **FastAPI / Swagger Docs** | `http://localhost:8000/docs` |
| **Health Check** | `http://localhost:8000/health` |
| **Mailpit Web UI** | `http://localhost:8025` |
| **MinIO Console** | `http://localhost:9001` |

---

## Testing & Load Benchmarking

- **Run Automated Tests (Isolated `ticket_test_db` & MinIO test bucket):**
  ```bash
  docker compose exec api uv run pytest -v
  ```

- **Seed Load-Test Users & Run Locust:**
  ```bash
  docker compose exec api uv run python -m load_tests.seed_load_users seed
  locust -f load_tests/locustfile.py --host http://localhost:8000
  ```

- **Cleanup Load-Test Data:**
  ```bash
  docker compose exec api uv run python -m load_tests.seed_load_users cleanup
  ```

---
> **Future Upgrades:** Custom domain with Cloudflare edge DNS/HTTPS, Sentry error monitoring, and Redis-backed rate limiting when scaling beyond 2 workers.
