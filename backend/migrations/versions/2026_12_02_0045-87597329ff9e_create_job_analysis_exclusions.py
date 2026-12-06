"""Create job_analysis_exclusions: postings the weekly job analysis does not send to the Agent again.

Revision ID: 87597329ff9e
Revises: 3cbf0057f8a3

failed: the Agent's answer did not validate; duplicate: same title and description as duplicate_of.
Each row keeps the posting's content_hash at the time, so a changed posting is considered again.
Results themselves go to job_postings_analyses and its child tables (migration 7d2c91a4e8b6).
Schema only: no data copy. RLS follows the backend-only access model (Supabase Data API disabled);
no anonymous/authenticated policies. The database owner applies this before merge.
"""
from alembic import op
import sqlalchemy as sa

revision = "87597329ff9e"
down_revision = "3cbf0057f8a3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('job_analysis_exclusions',
    sa.Column('job_posting_id', sa.Uuid(), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('source_content_hash', sa.Text(), nullable=False),
    sa.Column('duplicate_of', sa.Uuid(), nullable=True),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('recorded_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.CheckConstraint("reason IN ('failed', 'duplicate')", name='ck_jax_reason'),
    sa.CheckConstraint("(reason = 'duplicate') = (duplicate_of IS NOT NULL)", name='ck_jax_duplicate_of'),
    sa.CheckConstraint('duplicate_of <> job_posting_id', name='ck_jax_not_self'),
    sa.ForeignKeyConstraint(['duplicate_of'], ['job_postings.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['job_posting_id'], ['job_postings.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('job_posting_id')
    )
    op.create_index(op.f('ix_job_analysis_exclusions_duplicate_of'), 'job_analysis_exclusions', ['duplicate_of'],
                    unique=False)

    # Added by hand (autogenerate doesn't know about RLS); see the users migration.
    op.execute("ALTER TABLE job_analysis_exclusions ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index(op.f('ix_job_analysis_exclusions_duplicate_of'), table_name='job_analysis_exclusions')
    op.drop_table('job_analysis_exclusions')
