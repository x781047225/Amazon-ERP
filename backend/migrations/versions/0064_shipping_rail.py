"""Allow rail transport for shipping plans without changing existing records."""
from alembic import op
import sqlalchemy as sa
revision='0064'
down_revision='0063'
branch_labels=None
depends_on=None

def upgrade():
 op.drop_constraint('ck_shipping_task_state','shipping_tasks',type_='check')
 op.create_check_constraint('ck_shipping_task_state','shipping_tasks',"channel IN ('air','truck','rail','sea') AND status IN ('pending','packing','packed','deleted')")

def downgrade():
 if op.get_bind().scalar(sa.text("SELECT count(*) FROM shipping_tasks WHERE channel='rail'")):
  raise RuntimeError('Rail shipping plans exist; downgrade would invalidate their channel.')
 op.drop_constraint('ck_shipping_task_state','shipping_tasks',type_='check')
 op.create_check_constraint('ck_shipping_task_state','shipping_tasks',"channel IN ('air','truck','sea') AND status IN ('pending','packing','packed','deleted')")
