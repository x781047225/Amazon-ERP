"""Daily search-term contributions retained across weekly refreshes."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '0081'
down_revision = '0080'
branch_labels = depends_on = None


def upgrade():
    op.create_table('ads_keyword_days',
        sa.Column('profile_id', sa.String(40), sa.ForeignKey('ads_profiles.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('day', sa.Date(), primary_key=True),
        sa.Column('search_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ad_at', sa.DateTime(timezone=True)),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('rows', JSONB, nullable=False))


def downgrade():
    op.drop_table('ads_keyword_days')
