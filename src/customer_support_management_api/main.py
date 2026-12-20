from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from customer_support_management_api.api.v1.router import router as api_router
from customer_support_management_api.services.storage_service import (
    check_storage_health,
    init_storage_buckets,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Ensure MinIO buckets exist
    init_storage_buckets()
    yield


app = FastAPI(
    title="Customer Support Management Api",
    description="Backend API for customer support ticketing — ticket assignment, conversations, and RBAC.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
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