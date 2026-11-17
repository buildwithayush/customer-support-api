from fastapi import FastAPI

from customer_support_management_api.api.v1.router import router as api_router

app = FastAPI(
    title="Customer Support Management Api",
    description="Backend API for customer support ticketing — ticket assignment, conversations, and RBAC.",
)

app.include_router(api_router, prefix="/api/v1")
