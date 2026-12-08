"""Create run_cache: paid Agent answers (project picks, action plans) cached per Skill Gap run.

Revision ID: 5c2e8f1a9d47
Revises: b6a6dbe64b1f

Replaces the local_results files the API wrote, which every redeploy erased. Schema only: no data
copy (a missing row only costs one more Agent call). RLS follows the backend-only access model
(Supabase Data API disabled); no anonymous/authenticated policies.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "5c2e8f1a9d47"
down_revision = "b6a6dbe64b1f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('run_cache',
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('key', sa.Text(), nullable=False),
    sa.Column('value', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("kind IN ('project_picks', 'action_plan')", name='ck_run_cache_kind'),
    sa.CheckConstraint("jsonb_typeof(value) = 'object'", name='ck_run_cache_value_object'),
    sa.ForeignKeyConstraint(['run_id'], ['skill_gap_runs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('run_id', 'kind', 'key')
    )

    # Added by hand (autogenerate doesn't know about RLS); see the users migration.
    op.execute("ALTER TABLE run_cache ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table('run_cache')
