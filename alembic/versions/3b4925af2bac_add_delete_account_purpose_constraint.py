"""add DELETE_ACCOUNT purpose constraint

Revision ID: 3b4925af2bac
Revises: 176a51139153
Create Date: 2026-12-27 04:14:22.071291

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3b4925af2bac'
down_revision: Union[str, Sequence[str], None] = '176a51139153'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_constraint(
        "email_verifications_purpose_check",
        "email_verifications",
        type_="check",
    )
    op.create_check_constraint(
        "ck_email_verifications_purpose",
        "email_verifications",
        "purpose IN ('REGISTER_CUSTOMER', 'AGENT_INVITE', 'RESET_PASSWORD', 'DELETE_ACCOUNT')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "email_verifications_purpose_check",
        "email_verifications",
        type_="check",
    )
    op.create_check_constraint(
        "ck_email_verifications_purpose",
        "email_verifications",
        "purpose IN ('REGISTER_CUSTOMER', 'AGENT_INVITE', 'RESET_PASSWORD')",
    )
