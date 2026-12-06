"""Add plan_items.position: the step order of a suggested action plan ("Add all").

Revision ID: 87997d3ab0f7
Revises: 3cbf0057f8a3

NULL for items saved one at a time; 1..n for the steps of the latest suggested plan of a role.
Nullable with no default, so existing rows need no backfill. The database owner applies this after merge.
"""
from alembic import op
import sqlalchemy as sa

revision = "87997d3ab0f7"
down_revision = "3cbf0057f8a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("plan_items", sa.Column("position", sa.SmallInteger(), nullable=True))
    op.create_check_constraint("ck_plan_items_position", "plan_items", "position IS NULL OR position >= 1")


def downgrade() -> None:
    op.drop_constraint("ck_plan_items_position", "plan_items", type_="check")
    op.drop_column("plan_items", "position")
