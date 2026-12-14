"""Explicit user company grants, independent of store access."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '0077'
down_revision = '0076'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('company_ids', JSONB(), nullable=False, server_default='[]'))


def downgrade():
    op.drop_column('users', 'company_ids')
