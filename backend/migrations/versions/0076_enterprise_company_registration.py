"""Store optional encrypted enterprise registration details."""
from alembic import op
import sqlalchemy as sa

revision = '0076'
down_revision = '0075'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('enterprise_companies', sa.Column('encrypted_registration', sa.Text(), nullable=True))


def downgrade():
    op.drop_column('enterprise_companies', 'encrypted_registration')
