import io
import itertools
import random

from locust import HttpUser, between, task
from PIL import Image

from customer_support_management_api.core.config import settings

# Thread-safe round-robin counters ensure each virtual user gets a seeded account.
_customer_counter = itertools.count(0)
_agent_counter = itertools.count(0)
_admin_counter = itertools.count(0)


def _generate_sample_png() -> bytes:
    """Create a lightweight valid PNG screenshot in memory for upload tasks."""
    img = Image.new("RGB", (100, 100), color=(30, 144, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


SAMPLE_SCREENSHOT_BYTES = _generate_sample_png()


class BaseAuthenticatedUser(HttpUser):
    abstract = True
    wait_time = between(1, 3)
    headers: dict[str, str] = {}

    def login_with_email(self, email: str) -> None:
        res = self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": settings.LOAD_TEST_PASSWORD},
            name="/api/v1/auth/login",
        )
        if res.status_code == 200:
            token = res.json()["access_token"]
            self.headers = {"Authorization": f"Bearer {token}"}
        else:
            print(f"[LOGIN FAILED] {email} -> {res.status_code}: {res.text}")


class CustomerUser(BaseAuthenticatedUser):
    """~83% Traffic: Customers raising and checking their support tickets."""

    weight = 10

    def on_start(self) -> None:
        idx = next(_customer_counter) % settings.CUSTOMER_COUNT
        self.login_with_email(f"locust_customer_{idx}{settings.LOAD_DOMAIN}")

    @task(5)
    def view_my_tickets(self) -> None:
        if not self.headers:
            return
        self.client.get(
            "/api/v1/tickets/my",
            headers=self.headers,
            name="/api/v1/tickets/my",
        )

    @task(2)
    def create_support_ticket(self) -> None:
        if not self.headers:
            return
        priority = random.choice(["LOW", "MEDIUM", "HIGH", "URGENT"])
        # 50% tickets with screenshot attachment, 50% text-only
        if random.random() < 0.5:
            self.client.post(
                "/api/v1/tickets/",
                data={
                    "title": f"Load Test Issue #{random.randint(1000, 99999)}",
                    "description": "Automated Locust customer load test issue description.",
                    "priority": priority,
                },
                files=[
                    (
                        "problem_images",
                        ("issue.png", SAMPLE_SCREENSHOT_BYTES, "image/png"),
                    )
                ],
                headers=self.headers,
                name="/api/v1/tickets/ [with-image]",
            )
        else:
            self.client.post(
                "/api/v1/tickets/",
                data={
                    "title": f"Load Test Text Issue #{random.randint(1000, 99999)}",
                    "description": "Automated Locust text-only ticket creation load test.",
                    "priority": priority,
                },
                headers=self.headers,
                name="/api/v1/tickets/ [text-only]",
            )

    @task(1)
    def check_profile(self) -> None:
        if not self.headers:
            return
        self.client.get(
            "/api/v1/auth/me",
            headers=self.headers,
            name="/api/v1/auth/me",
        )


class AgentUser(BaseAuthenticatedUser):
    """~17% Traffic: Support agents viewing pool, claiming tickets, and uploading proof."""

    weight = 2

    def on_start(self) -> None:
        idx = next(_agent_counter) % settings.AGENT_COUNT
        self.login_with_email(f"locust_agent_{idx}{settings.LOAD_DOMAIN}")

    @task(4)
    def view_open_pool(self) -> None:
        if not self.headers:
            return
        self.client.get(
            "/api/v1/tickets/pool",
            headers=self.headers,
            name="/api/v1/tickets/pool",
        )

    @task(3)
    def claim_ticket_from_pool(self) -> None:
        if not self.headers:
            return
        pool_res = self.client.get(
            "/api/v1/tickets/pool",
            headers=self.headers,
            name="/api/v1/tickets/pool",
        )
        if pool_res.status_code != 200 or not pool_res.json():
            return

        target_ticket = random.choice(pool_res.json())
        ticket_id = target_ticket["id"]

        with self.client.post(
            f"/api/v1/tickets/{ticket_id}/assign",
            headers=self.headers,
            name="/api/v1/tickets/{id}/assign",
            catch_response=True,
        ) as res:
            # 409 (another agent won race) & 400 (5-ticket active quota) are valid business guards
            if res.status_code in (200, 400, 409):
                res.success()

    @task(2)
    def resolve_assigned_ticket(self) -> None:
        if not self.headers:
            return
        assigned_res = self.client.get(
            "/api/v1/tickets/assigned",
            headers=self.headers,
            name="/api/v1/tickets/assigned",
        )
        if assigned_res.status_code != 200:
            return

        actionable = [
            t for t in assigned_res.json() if t["status"] in ("IN_PROGRESS", "REOPENED")
        ]
        if not actionable:
            return

        ticket_id = actionable[0]["id"]
        with self.client.post(
            f"/api/v1/tickets/{ticket_id}/resolve",
            data={
                "resolution_note": "Verified logs and fixed customer issue during load test."
            },
            files=[
                (
                    "resolution_images",
                    ("proof.png", SAMPLE_SCREENSHOT_BYTES, "image/png"),
                )
            ],
            headers=self.headers,
            name="/api/v1/tickets/{id}/resolve",
            catch_response=True,
        ) as res:
            if res.status_code in (200, 400):
                res.success()


class AdminUser(BaseAuthenticatedUser):
    """Fixed 2 Admins: Auditing tickets and approving processed resolutions."""

    fixed_count = 2

    def on_start(self) -> None:
        idx = next(_admin_counter) % settings.ADMIN_COUNT
        self.login_with_email(f"locust_admin_{idx}{settings.LOAD_DOMAIN}")

    @task(3)
    def list_all_tickets(self) -> None:
        if not self.headers:
            return
        self.client.get(
            "/api/v1/tickets/admin/all",
            headers=self.headers,
            name="/api/v1/tickets/admin/all",
        )

    @task(2)
    def approve_processed_ticket(self) -> None:
        if not self.headers:
            return
        res = self.client.get(
            "/api/v1/tickets/admin/all?status=PROCESSED",
            headers=self.headers,
            name="/api/v1/tickets/admin/all?status=PROCESSED",
        )
        if res.status_code != 200 or not res.json():
            return

        ticket_id = res.json()[0]["id"]
        with self.client.post(
            f"/api/v1/tickets/admin/{ticket_id}/review",
            json={
                "decision": "APPROVE",
                "review_note": "Verified resolution proof during load test.",
            },
            headers=self.headers,
            name="/api/v1/tickets/admin/{id}/review",
            catch_response=True,
        ) as review_res:
            if review_res.status_code in (200, 400):
                review_res.success()

    @task(1)
    def list_closed_tickets(self) -> None:
        if not self.headers:
            return
        self.client.get(
            "/api/v1/tickets/admin/closed",
            headers=self.headers,
            name="/api/v1/tickets/admin/closed",
        )
