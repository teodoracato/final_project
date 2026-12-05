"""add unique constraint on project name

Makes project names unique, so creating a duplicate project returns 409
instead of silently creating a second row.

Revision ID: 34a34acedd9f
Revises: 298626d5de2e
Create Date: 2026-11-30 20:16:18.803267

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "34a34acedd9f"
down_revision: str | Sequence[str] | None = "298626d5de2e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSTRAINT_NAME = "uq_projects_name"


def upgrade() -> None:
    op.create_unique_constraint(CONSTRAINT_NAME, "projects", ["name"])


def downgrade() -> None:
    op.drop_constraint(CONSTRAINT_NAME, "projects", type_="unique")
