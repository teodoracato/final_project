"""create projects table

Baseline migration. It recreates the table exactly as the original
`Base.metadata.create_all` version created it (no unique constraint yet).
Databases that were created before Alembic was added must be stamped to this
revision (`alembic stamp 298626d5de2e`) instead of being upgraded from scratch.

Revision ID: 298626d5de2e
Revises:
Create Date: 2026-11-30 20:15:49.794707

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "298626d5de2e"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("projects")
