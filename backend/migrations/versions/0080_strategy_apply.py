"""Durable advertising strategy application queue."""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from alembic import op

revision='0080'
down_revision='0079'
branch_labels=None
depends_on=None


def upgrade():
    op.create_table('ads_strategy_apply_jobs',
        sa.Column('id',sa.String(36),primary_key=True),
        sa.Column('user_id',sa.Integer(),nullable=False,index=True),
        sa.Column('template_id',sa.String(36),nullable=False),
        sa.Column('name',sa.String(120),nullable=False),
        sa.Column('revision',sa.Integer(),nullable=False),
        sa.Column('payload',JSONB,nullable=False),
        sa.Column('status',sa.String(20),nullable=False,index=True),
        sa.Column('checked',sa.Integer(),nullable=False),
        sa.Column('total',sa.Integer(),nullable=False),
        sa.Column('error',sa.Text()),
        sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),
        sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False))


def downgrade():
    op.drop_table('ads_strategy_apply_jobs')
