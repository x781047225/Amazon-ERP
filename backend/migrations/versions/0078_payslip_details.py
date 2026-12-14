"""Keep the encrypted calculation behind a published monthly payslip."""
import sqlalchemy as sa
from alembic import op

revision = '0078'
down_revision = '0077'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('enterprise_payslips', sa.Column('encrypted_details', sa.Text()))


def downgrade():
    op.drop_column('enterprise_payslips', 'encrypted_details')
