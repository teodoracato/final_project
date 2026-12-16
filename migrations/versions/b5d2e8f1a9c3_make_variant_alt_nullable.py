"""make variants.alt nullable and store ALT "." as NULL

Revision ID: b5d2e8f1a9c3
Revises: e30d7f411f36
Create Date: 2026-12-07 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b5d2e8f1a9c3"
down_revision: str | Sequence[str] | None = "e30d7f411f36"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column("variants", "alt", existing_type=sa.String(), nullable=True)
    op.execute("UPDATE variants SET alt = NULL WHERE alt = '.'")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("UPDATE variants SET alt = '.' WHERE alt IS NULL")
    op.alter_column("variants", "alt", existing_type=sa.String(), nullable=False)
