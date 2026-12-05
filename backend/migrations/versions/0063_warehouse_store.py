"""Optional store binding for local warehouses."""
from alembic import op
import sqlalchemy as sa
revision='0063'
down_revision='0062'
branch_labels=None
depends_on=None
def upgrade():
 op.add_column('local_warehouses',sa.Column('store',sa.String(120),nullable=True))
 op.create_index('ix_local_warehouses_store','local_warehouses',['store'])
def downgrade():
 op.drop_index('ix_local_warehouses_store',table_name='local_warehouses')
 op.drop_column('local_warehouses','store')
