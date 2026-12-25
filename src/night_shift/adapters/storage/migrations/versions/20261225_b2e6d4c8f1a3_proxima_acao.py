"""proxima acao da candidatura

Revision ID: b2e6d4c8f1a3
Revises: f7d2c9b4a1e6
Create Date: 2026-12-25 20:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b2e6d4c8f1a3"
down_revision: str | None = "f7d2c9b4a1e6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("applications", schema=None) as batch_op:
        batch_op.add_column(sa.Column("next_action", sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column("next_action_on", sa.Date(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("applications", schema=None) as batch_op:
        batch_op.drop_column("next_action_on")
        batch_op.drop_column("next_action")
