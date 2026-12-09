"""Independent, manually entered final purchase document amount."""
from alembic import op
import sqlalchemy as sa
revision='0066'
down_revision='0065'
branch_labels=None
depends_on=None

def upgrade():
 op.create_table('purchase_document_prices',
  sa.Column('document_number',sa.String(40),primary_key=True),
  sa.Column('actual_total',sa.Numeric(18,2),nullable=True),
  sa.Column('freight',sa.Numeric(18,4),nullable=False,server_default='0'),
  sa.Column('extra_cost',sa.Numeric(18,4),nullable=False,server_default='0'),
  sa.CheckConstraint('(actual_total IS NULL OR actual_total >= 0) AND freight >= 0 AND extra_cost >= 0',name='ck_purchase_document_actual_total'))

 op.execute('LOCK TABLE purchase_orders IN SHARE ROW EXCLUSIVE MODE')
 op.execute("""
 INSERT INTO purchase_document_prices(document_number,extra_cost,freight)
 SELECT coalesce(document_number,'PO'||to_char(created_at,'YYYYMMDD')||'-'||lpad(id::text,6,'0')),sum(extra_cost),0
 FROM purchase_orders WHERE deleted_at IS NULL
 GROUP BY 1
 """)
 op.execute('UPDATE purchase_orders SET extra_cost=0 WHERE deleted_at IS NULL')

def downgrade():
 # Move document fees back once, without duplicating them across detail rows.
 op.execute("""
 UPDATE purchase_orders o SET extra_cost=o.extra_cost+p.extra_cost+p.freight
 FROM purchase_document_prices p WHERE o.id=(
  SELECT min(x.id) FROM purchase_orders x WHERE x.deleted_at IS NULL AND
  coalesce(x.document_number,'PO'||to_char(x.created_at,'YYYYMMDD')||'-'||lpad(x.id::text,6,'0'))=p.document_number)
 """)
 op.drop_table('purchase_document_prices')
