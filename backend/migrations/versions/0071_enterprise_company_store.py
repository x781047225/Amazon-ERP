"""Bind enterprise companies to ERP stores."""
from alembic import op
import sqlalchemy as sa

revision = '0071'
down_revision = '0070'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('enterprise_companies', sa.Column('store', sa.String(80)))
    op.create_index('ix_enterprise_companies_store', 'enterprise_companies', ['store'])


def downgrade():
    op.drop_index('ix_enterprise_companies_store', table_name='enterprise_companies')
    op.drop_column('enterprise_companies', 'store')
