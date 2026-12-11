"""Record an external counterparty on ordinary cash movements."""
from alembic import op
import sqlalchemy as sa

revision = '0070'
down_revision = '0069'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('enterprise_entries', sa.Column(
        'counterparty', sa.String(120), nullable=False, server_default='',
    ))


def downgrade():
    op.drop_column('enterprise_entries', 'counterparty')
