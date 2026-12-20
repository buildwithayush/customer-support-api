import asyncio
from getpass import getpass

from sqlalchemy import select

from customer_support_management_api.core.database import AsyncSessionLocal
from customer_support_management_api.core.security import hash_password
from customer_support_management_api.models.user_model import User


async def seed_first_admin():
    print("\n--- [System Bootstrap: Create First Super Admin] ---")
    email = input("Enter Admin Email: ").strip()
    name = input("Enter Admin Full Name: ").strip()

    # Password remains hidden in the terminal screen for security
    password = getpass("Enter Admin Password (min 8 chars): ").strip()

    if len(password) < 8:
        print("\nError: Password must be at least 8 characters long.")
        return

    async with AsyncSessionLocal() as db:
        # 1. Idempotency Guard: Check if email is already registered
        query = select(User).where(User.email == email)
        result = await db.execute(query)
        existing_user = result.scalar_one_or_none()

        if existing_user:
            print(f"\nError: User with email '{email}' already exists.")
            return

        # 2. Direct Admin Creation (Bypasses staging, pre-verified)
        admin_user = User(
            email=email,
            name=name,
            password_hash=hash_password(password),
            role="admin",
            email_verified=True,
        )

        db.add(admin_user)
        await db.commit()
        await db.refresh(admin_user)

        print(
            f"\nSuccess: Super Admin '{name}' created successfully with ID: {admin_user.id}"
        )


if __name__ == "__main__":
    asyncio.run(seed_first_admin())
