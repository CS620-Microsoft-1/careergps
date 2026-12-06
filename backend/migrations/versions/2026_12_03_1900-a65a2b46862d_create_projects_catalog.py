"""Create the projects catalog.

Revision ID: a65a2b46862d
Revises: 3cbf0057f8a3
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "a65a2b46862d"
down_revision = "4a1fbcaf4472"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("source_url", sa.Text()),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("details", JSONB(), nullable=False),
        sa.CheckConstraint("btrim(id) <> ''", name="ck_projects_id"),
        sa.CheckConstraint("jsonb_typeof(details) = 'object'", name="ck_projects_details"),
    )
    op.create_index("ix_projects_active_sort_order", "projects", ["active", "sort_order"])
    op.execute("ALTER TABLE projects ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("projects")
