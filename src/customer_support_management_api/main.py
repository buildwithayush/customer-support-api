from contextlib import asynccontextmanager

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

@app.get("/health", tags=["Health"])
async def health_check():
    return {
        "status": "healthy",
        "service": "support-ticket-api",
        "storage_connected": check_storage_health(),
    }