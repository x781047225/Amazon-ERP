"""Track purchase plan modification times for list ordering."""
from alembic import op
import sqlalchemy as sa
revision='0067'
down_revision='0066'
branch_labels=None
depends_on=None

def upgrade():
 op.add_column('purchase_plans',sa.Column('updated_at',sa.DateTime(timezone=True),nullable=True))
 op.execute('UPDATE purchase_plans SET updated_at = created_at')
 op.alter_column('purchase_plans','updated_at',nullable=False)

def downgrade():
 op.drop_column('purchase_plans','updated_at')
