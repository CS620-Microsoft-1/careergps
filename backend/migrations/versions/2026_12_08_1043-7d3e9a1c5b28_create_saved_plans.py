"""Create saved_plans: action plans a student saved as named snapshots, several per role.

Revision ID: 7d3e9a1c5b28
Revises: 5c2e8f1a9d47

Each row keeps what "Add all" used to drop: title, summary, mode, the gaps it targeted, and the steps
with the mentor's reasons (JSONB, in order). Status and progress are computed from plan_items, never
stored. skill_gap_run_id is provenance only (no foreign key: runs go with their résumé). Schema only:
no data copy. RLS follows the backend-only access model (Supabase Data API disabled); no
anonymous/authenticated policies. The database owner applies this after merge.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "7d3e9a1c5b28"
down_revision = "5c2e8f1a9d47"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('saved_plans',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('job_family', sa.Text(), nullable=False),
    sa.Column('title', sa.Text(), nullable=False),
    sa.Column('summary', sa.Text(), nullable=False),
    sa.Column('mode', sa.Text(), nullable=False),
    sa.Column('skill_ids', postgresql.ARRAY(sa.Text()), nullable=False),
    sa.Column('source', sa.Text(), nullable=False),
    sa.Column('skill_gap_run_id', sa.Uuid(), nullable=False),
    sa.Column('steps', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('alongside', postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'[]'::jsonb"), nullable=False),
    sa.Column('saved_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True),
    sa.CheckConstraint("job_family IN ('software_engineer', 'data_analyst', 'ai_engineer')", name='ck_saved_plans_job_family'),
    sa.CheckConstraint("mode IN ('full', 'selected')", name='ck_saved_plans_mode'),
    sa.CheckConstraint("source IN ('agent', 'rules')", name='ck_saved_plans_source'),
    sa.CheckConstraint("btrim(title) <> '' AND char_length(title) <= 200", name='ck_saved_plans_title'),
    sa.CheckConstraint("char_length(summary) <= 1000", name='ck_saved_plans_summary'),
    sa.CheckConstraint("cardinality(skill_ids) >= 1", name='ck_saved_plans_skill_ids'),
    sa.CheckConstraint("jsonb_typeof(steps) = 'array' AND jsonb_array_length(steps) >= 1", name='ck_saved_plans_steps'),
    sa.CheckConstraint("jsonb_typeof(alongside) = 'array'", name='ck_saved_plans_alongside'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_saved_plans_user_family_saved_at', 'saved_plans',
                    ['user_id', 'job_family', sa.text('saved_at DESC')], unique=False)

    # Added by hand (autogenerate doesn't know about RLS); see the users migration.
    op.execute("ALTER TABLE saved_plans ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index('ix_saved_plans_user_family_saved_at', table_name='saved_plans')
    op.drop_table('saved_plans')
