"""Record when enterprise ledger entries are reconciled."""
from alembic import op
import sqlalchemy as sa

revision = '0073'
down_revision = '0072'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('enterprise_entries', sa.Column('reconciled_at', sa.DateTime(timezone=True)))


def downgrade():
    op.drop_column('enterprise_entries', 'reconciled_at')
