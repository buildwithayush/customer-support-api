# Customer Support & Ticket Management API

> Async-first support ticket backend built with **FastAPI**, **PostgreSQL 17**, **SQLAlchemy 2.0**, **MinIO (S3)**, and **Mailpit** — featuring OTP-staged authentication, RBAC, atomic ticket workflows, automated CI tests, and Locust load benchmarks.

![Release](https://img.shields.io/badge/release-v1.0.0-0ea5e9?style=flat-square)
![CI](https://github.com/buildwithayush/customer-support-api/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Async-009688?style=flat-square&logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-Pytest%20%7C%20Locust-34d399?style=flat-square)


---

## System Architecture

<p align="center">
  <img src="./architecture.svg" alt="Customer Support Ticket Management API Architecture" width="100%" />
</p>

---

## Core Features (`v1.0.0`)

- **Authentication & OTP Staging:** Customer signup with a unified `email_verifications` staging table, expiring 6-digit OTP hashes, Argon2id password hashing, and stateless JWT (`HTTPBearer`).
- **Role-Based Access Control (RBAC):** Fine-grained permissions across `customer`, `agent`, and `admin` roles, including initial super-admin seeding and `is_active` account revocation.
- **User Lifecycle & Onboarding:** Admin-driven agent invitations, forgot/reset password OTP flows, and agent soft-deactivation that automatically releases active tickets back to the `OPEN` pool.
- **Ticket Workflow & Integrity:** Complete lifecycle (`OPEN` → `IN_PROGRESS` → `PROCESSED` → `CLOSED` / `REOPENED`), 5-ticket active quota per agent, IDOR protection, and race-safe assignment handling.
- **Object Storage Pipeline:** Async image uploads with MIME/size validation, Pillow WebP compression, and MinIO dual-client presigned URLs.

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
│       │       │   ├── auth_routes.py    # Auth, OTP, login & user lifecycle routes
│       │       │   └── ticket_routes.py  # Customer, agent & admin ticket routes
│       │       ├── deps.py               # Auth, DB & RBAC dependencies
│       │       └── router.py             # API v1 router aggregation
│       ├── core/                         # Config, async DB engine, security/JWT
│       ├── models/                       # SQLAlchemy ORM models
│       ├── schemas/                      # Pydantic v2 request/response schemas
│       ├── services/                     # Auth, ticket, user, email & MinIO services
│       ├── __init__.py
│       └── main.py                       # FastAPI app entrypoint & lifespan hooks
├── tests/                                # Pytest-asyncio suite (auth, tickets, RBAC, IDOR)
├── .env.example                          # Environment variables template
├── alembic.ini                           # Alembic configuration
├── architecture.svg                      # Animated system architecture diagram
├── compose.yml                           # API, PostgreSQL 17, MinIO & Mailpit stack
├── Dockerfile                            # Multi-stage Docker build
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

## Roadmap (`v1.1.0`)

- [ ] `StorageProvider` abstraction (MinIO for local/testing, **Supabase Storage** for production)
- [ ] `EmailProvider` abstraction (Mailpit SMTP for local/testing, **Brevo** for production)
- [ ] Structured logging & request correlation ID middleware
- [ ] Rate limiting & production hardening