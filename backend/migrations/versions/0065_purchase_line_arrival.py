"""Persist the latest arrival time on each purchase detail, without changing stock."""
from alembic import op
import sqlalchemy as sa
revision='0065'
down_revision='0064'
branch_labels=None
depends_on=None

def upgrade():
 op.add_column('purchase_orders',sa.Column('arrived_at',sa.DateTime(timezone=True),nullable=True))
 # Prefer receipt-specific original times; old order-level metadata is a fallback
 # only when the line has no original receipt time. Ordinary receipts use audit time.
 op.execute("""
 WITH receipts AS (
  SELECT order_id,
   max(nullif(detail->'request'->>'arrived_at','')::timestamptz) AS original_time,
   max(created_at) AS recorded_time
  FROM purchase_events WHERE kind='received' GROUP BY order_id
 ), history AS (
  SELECT DISTINCT ON (target) target,detail
  FROM access_audit WHERE action='document_history_label' ORDER BY target,id DESC
 )
 UPDATE purchase_orders o SET arrived_at=coalesce(r.original_time,
  CASE WHEN h.detail->>'historical'='true' THEN nullif(h.detail->'business_times'->>'arrived_at','')::timestamptz END,
  r.recorded_time)
 FROM receipts r LEFT JOIN purchase_orders p ON p.id=r.order_id
 LEFT JOIN history h ON h.target='purchase_order:'||coalesce(p.document_number,'PO'||to_char(p.created_at,'YYYYMMDD')||'-'||lpad(p.id::text,6,'0'))
 WHERE o.id=r.order_id AND o.received>0
 """)

def downgrade():
 op.drop_column('purchase_orders','arrived_at')
