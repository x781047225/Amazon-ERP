"""Allow optional local posting and receipt times on enterprises' ledger entries."""
from alembic import op
import sqlalchemy as sa

revision = '0072'
down_revision = '0071'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('enterprise_entries', sa.Column('posted_time', sa.Time()))
    op.add_column('enterprise_entries', sa.Column('received_time', sa.Time()))
    op.create_check_constraint(
        'ck_enterprise_entry_received_time', 'enterprise_entries',
        'received_time IS NULL OR (received_on IS NOT NULL AND '
        '(received_on > posted_on OR posted_time IS NULL OR received_time >= posted_time))',
    )


def downgrade():
    op.drop_constraint('ck_enterprise_entry_received_time', 'enterprise_entries', type_='check')
    op.drop_column('enterprise_entries', 'received_time')
    op.drop_column('enterprise_entries', 'posted_time')
