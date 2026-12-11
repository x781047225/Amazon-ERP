"""Store optional encrypted account numbers for enterprise cashbooks."""
from alembic import op
import sqlalchemy as sa

revision = '0074'
down_revision = '0073'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'enterprise_account_numbers',
        sa.Column('company_id', sa.Integer(), sa.ForeignKey('enterprise_companies.id'), primary_key=True),
        sa.Column('name', sa.String(120), primary_key=True),
        sa.Column('encrypted_number', sa.LargeBinary(), nullable=False),
        sa.Column('last_four', sa.String(4), nullable=False),
    )


def downgrade():
    op.drop_table('enterprise_account_numbers')
