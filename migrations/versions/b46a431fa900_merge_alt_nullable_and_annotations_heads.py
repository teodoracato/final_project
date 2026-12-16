"""merge alt nullable and annotations heads

Revision ID: b46a431fa900
Revises: b5d2e8f1a9c3, b8cbaf9c82a0
Create Date: 2026-12-11 23:16:42.023974

"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "b46a431fa900"
down_revision: str | Sequence[str] | None = ("b5d2e8f1a9c3", "b8cbaf9c82a0")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
