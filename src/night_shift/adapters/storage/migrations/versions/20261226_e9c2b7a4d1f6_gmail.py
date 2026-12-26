"""conversa e resposta no gmail

Revision ID: e9c2b7a4d1f6
Revises: d4a8f3b6c2e1
Create Date: 2026-12-26 02:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e9c2b7a4d1f6"
down_revision: str | None = "d4a8f3b6c2e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("outreach", schema=None) as batch_op:
        batch_op.add_column(sa.Column("gmail_thread_id", sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column("reply_at", sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column("reply_kind", sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column("reply_from", sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column("reply_snippet", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("outreach", schema=None) as batch_op:
        for column in (
            "reply_snippet",
            "reply_from",
            "reply_kind",
            "reply_at",
            "gmail_thread_id",
        ):
            batch_op.drop_column(column)
