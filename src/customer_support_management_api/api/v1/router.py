from fastapi import APIRouter

from customer_support_management_api.api.v1.routes import auth_routes, ticket_routes

router = APIRouter()
router.include_router(auth_routes.router, prefix="/auth", tags=["Authentication"])
router.include_router(
    ticket_routes.router, prefix="/tickets", tags=["Tickets"]
)
