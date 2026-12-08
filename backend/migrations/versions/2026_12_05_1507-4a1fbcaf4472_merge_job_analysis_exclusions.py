"""merge job analysis exclusions

Revision ID: 4a1fbcaf4472
Revises: 87597329ff9e, 87997d3ab0f7
Create Date: 2026-12-05 15:07:58.921580

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4a1fbcaf4472'
down_revision: Union[str, Sequence[str], None] = ('87597329ff9e', '87997d3ab0f7')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
