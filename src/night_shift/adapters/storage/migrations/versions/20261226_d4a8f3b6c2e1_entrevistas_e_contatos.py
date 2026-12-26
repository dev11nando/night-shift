"""material de entrevista e contatos do linkedin

Revision ID: d4a8f3b6c2e1
Revises: b2e6d4c8f1a3
Create Date: 2026-12-26 01:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4a8f3b6c2e1"
down_revision: str | None = "b2e6d4c8f1a3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "contacts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("company", sa.String(length=200), nullable=False),
        sa.Column("position", sa.String(length=200), nullable=True),
        sa.Column("url", sa.String(length=500), nullable=True),
        sa.Column("connected_on", sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contacts")),
    )
    op.create_table(
        "interview_materials",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["job_id"], ["jobs.id"], name=op.f("fk_interview_materials_job_id_jobs")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_interview_materials")),
        sa.UniqueConstraint("job_id", name=op.f("uq_interview_materials_job_id")),
    )


def downgrade() -> None:
    op.drop_table("interview_materials")
    op.drop_table("contacts")
