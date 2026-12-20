import asyncio
import sys

from sqlalchemy import delete, select

from customer_support_management_api.core.config import settings
from customer_support_management_api.core.database import AsyncSessionLocal
from customer_support_management_api.core.security import hash_password
from customer_support_management_api.models.ticket_model import Ticket
from customer_support_management_api.models.user_model import User
from customer_support_management_api.models.verification_model import EmailVerification
from customer_support_management_api.services.storage_service import (
    delete_ticket_images,
)


async def seed_load_data() -> None:
    async with AsyncSessionLocal() as db:
        # Check if already seeded
        existing = (
            await db.execute(
                select(User).where(
                    User.email == f"locust_customer_0{settings.LOAD_DOMAIN}"
                )
            )
        ).scalar_one_or_none()
        if existing:
            print("Load test users already seeded. Run 'cleanup' first if resetting.")
            return

        hashed_pw = hash_password(settings.LOAD_TEST_PASSWORD)
        users_to_create: list[User] = []

        # 1. Customers
        for i in range(settings.CUSTOMER_COUNT):
            users_to_create.append(
                User(
                    name=f"Locust Customer {i}",
                    email=f"locust_customer_{i}{settings.LOAD_DOMAIN}",
                    password_hash=hashed_pw,
                    role="customer",
                    email_verified=True,
                    is_active=True,
                )
            )

        # 2. Agents
        for i in range(settings.AGENT_COUNT):
            users_to_create.append(
                User(
                    name=f"Locust Agent {i}",
                    email=f"locust_agent_{i}{settings.LOAD_DOMAIN}",
                    password_hash=hashed_pw,
                    role="agent",
                    email_verified=True,
                    is_active=True,
                )
            )

        # 3. Admins
        for i in range(settings.ADMIN_COUNT):
            users_to_create.append(
                User(
                    name=f"Locust Admin {i}",
                    email=f"locust_admin_{i}{settings.LOAD_DOMAIN}",
                    password_hash=hashed_pw,
                    role="admin",
                    email_verified=True,
                    is_active=True,
                )
            )

        db.add_all(users_to_create)
        await db.flush()

        # 4. Initial OPEN tickets so agents have immediate pool work
        customers = [u for u in users_to_create if u.role == "customer"]
        tickets = [
            Ticket(
                title=f"Locust Seeded Issue #{i + 1}",
                description="Pre-seeded open ticket for agent pool load testing.",
                priority="MEDIUM",
                status="OPEN",
                customer_id=customers[i % len(customers)].id,
            )
            for i in range(settings.INITIAL_OPEN_TICKETS)
        ]
        db.add_all(tickets)

        await db.commit()
        print(
            f"Seeded {settings.CUSTOMER_COUNT} customers, {settings.AGENT_COUNT} agents, "
            f"{settings.ADMIN_COUNT} admins, and {settings.INITIAL_OPEN_TICKETS} open tickets."
        )


async def cleanup_load_data() -> None:
    async with AsyncSessionLocal() as db:
        user_ids_query = select(User.id).where(
            User.email.like(f"locust_%{settings.LOAD_DOMAIN}")
        )
        user_ids = list((await db.execute(user_ids_query)).scalars().all())

        if not user_ids:
            print("No Locust load test data found to clean up.")
            return

        # 1. Collect MinIO image paths from load-test tickets
        tickets_query = select(Ticket).where(Ticket.customer_id.in_(user_ids))
        tickets = list((await db.execute(tickets_query)).scalars().all())

        image_paths: list[str] = []
        for t in tickets:
            if t.problem_images:
                image_paths.extend(t.problem_images)
            if t.resolution_images:
                image_paths.extend(t.resolution_images)

        if image_paths:
            await delete_ticket_images(
                image_paths, bucket_name=settings.STORAGE_TEST_BUCKET_NAME
            )

        # 2. Delete tickets, staging rows, and users
        await db.execute(delete(Ticket).where(Ticket.customer_id.in_(user_ids)))
        await db.execute(
            delete(EmailVerification).where(
                EmailVerification.email.like(f"locust_%{settings.LOAD_DOMAIN}")
            )
        )
        await db.execute(delete(User).where(User.id.in_(user_ids)))
        await db.commit()

        print(
            f"Cleaned up {len(user_ids)} users, {len(tickets)} tickets, "
            f"and {len(image_paths)} MinIO objects."
        )


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "seed"
    if action == "seed":
        asyncio.run(seed_load_data())
    elif action == "cleanup":
        asyncio.run(cleanup_load_data())
    else:
        print("Usage: python -m load_tests.seed_load_users [seed|cleanup]")
