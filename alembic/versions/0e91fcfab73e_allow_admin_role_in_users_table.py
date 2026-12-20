"""allow admin role in users table

Revision ID: 0e91fcfab73e
Revises: dd6167dbce4c
Create Date: 2026-11-09 21:51:43.560806

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0e91fcfab73e"
down_revision: str | Sequence[str] | None = "dd6167dbce4c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:

    op.drop_constraint("check_user_role", "users", type_="check")

    op.create_check_constraint(
        "check_user_role", "users", "role IN ('customer', 'agent', 'admin')"
    )


def downgrade() -> None:
    op.drop_constraint("check_user_role", "users", type_="check")
    op.create_check_constraint(
        "check_user_role", "users", "role IN ('customer', 'agent')"
    )
