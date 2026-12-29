import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded

from customer_support_management_api.api.v1.router import router as api_router
from customer_support_management_api.core.config import settings
from customer_support_management_api.core.logging_config import app_logger
from customer_support_management_api.core.rate_limiter import get_client_ip, limiter
from customer_support_management_api.services.storage_service import (
    check_storage_health,
    init_storage_buckets,
)

# Do not log these paths to avoid noisy logs.
SKIP_LOG_PATHS = {"/health", "/docs", "/redoc", "/openapi.json", "/favicon.ico"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_storage_buckets()
    app_logger.info("API started successfully.")
    yield
    app_logger.info("API shutting down.")


app = FastAPI(
    title="Customer Support Management Api",
    description="Backend API for customer support ticketing — ticket assignment, conversations, and RBAC.",
    lifespan=lifespan,
    version="1.2.1"
)

# Configure the SlowAPI rate limiter and a clean 429 response.
app.state.limiter = limiter


@app.exception_handler(RateLimitExceeded)
async def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded):
    client_ip = get_client_ip(request)
    app_logger.warning(
        f"RATE_LIMIT | ip={client_ip} | {request.method} {request.url.path} -> 429"
    )
    return JSONResponse(
        status_code=429,
        content={"detail": "Too many requests. Please try again later."},
        headers={"Retry-After": "60"},
    )


# Log each HTTP request and return a consistent 500 response when a handler fails.
@app.middleware("http")
async def request_logging_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:8]
    start_time = time.perf_counter()
    client_ip = get_client_ip(request)
    path = request.url.path

    try:
        response = await call_next(request)
    except Exception:
        duration_ms = round((time.perf_counter() - start_time) * 1000, 1)
        app_logger.exception(
            f"req={request_id} | ip={client_ip} | "
            f"{request.method} {path} -> 500 ({duration_ms}ms)"
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error.", "request_id": request_id},
            headers={"X-Request-ID": request_id},
        )

    duration_ms = round((time.perf_counter() - start_time) * 1000, 1)
    response.headers["X-Request-ID"] = request_id

    if path not in SKIP_LOG_PATHS:
        log_msg = (
            f"req={request_id} | ip={client_ip} | "
            f"{request.method} {path} -> {response.status_code} ({duration_ms}ms)"
        )
        if response.status_code >= 500:
            app_logger.error(log_msg)
        elif response.status_code >= 400:
            app_logger.warning(log_msg)
        else:
            app_logger.info(log_msg)

    return response


# Add CORS last so it remains the outermost middleware.
allowed_origins = [
    origin.strip()
    for origin in settings.CORS_ORIGINS.split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)

app.include_router(api_router, prefix="/api/v1")


def _use_swagger_binary_file_format(value: Any) -> None:
    if isinstance(value, dict):
        if value.get("contentMediaType") == "application/octet-stream":
            value.pop("contentMediaType")
            # Swagger UI's multipart file picker expects the OpenAPI binary format.
            value["format"] = "binary"
        for nested_value in value.values():
            _use_swagger_binary_file_format(nested_value)
    elif isinstance(value, list):
        for nested_value in value:
            _use_swagger_binary_file_format(nested_value)


original_openapi = app.openapi

def custom_openapi() -> dict[str, Any]:
    if app.openapi_schema:
        return app.openapi_schema

    openapi_schema = original_openapi()
    _use_swagger_binary_file_format(openapi_schema)
    return openapi_schema


app.openapi = custom_openapi

@app.get("/health", tags=["Health"])
async def health_check():
    return {
        "status": "healthy",
        "service": "support-ticket-api",
        "storage_connected": check_storage_health(),
    }