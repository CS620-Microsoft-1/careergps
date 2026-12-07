"""Create market_demand_snapshots: skill demand per role, computed weekly from the job analysis tables.

Revision ID: b6a6dbe64b1f
Revises: a65a2b46862d

One row per computed snapshot (scripts/build_demand_snapshot.py); the API reads the newest one and
falls back to the shipped market_snapshot.json while the table is empty.
Schema only: no data copy. RLS follows the backend-only access model (Supabase Data API disabled);
no anonymous/authenticated policies.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "b6a6dbe64b1f"
down_revision = "a65a2b46862d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('market_demand_snapshots',
    sa.Column('id', sa.Uuid(), server_default=sa.text('gen_random_uuid()'), nullable=False),
    sa.Column('generated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('fingerprint', sa.Text(), nullable=False),
    sa.Column('snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('provenance', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('fingerprint')
    )
    op.create_index(op.f('ix_market_demand_snapshots_generated_at'), 'market_demand_snapshots', ['generated_at'],
                    unique=False)

    # Added by hand (autogenerate doesn't know about RLS); see the users migration.
    op.execute("ALTER TABLE market_demand_snapshots ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index(op.f('ix_market_demand_snapshots_generated_at'), table_name='market_demand_snapshots')
    op.drop_table('market_demand_snapshots')
