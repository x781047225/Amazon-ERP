"""Add optional user name and email without changing login identities."""
from alembic import op
import sqlalchemy as sa
revision='0068'
down_revision='0067'
branch_labels=None
depends_on=None

def upgrade():
 op.add_column('users',sa.Column('name',sa.String(100),nullable=False,server_default=''))
 op.add_column('users',sa.Column('email',sa.String(254),nullable=False,server_default=''))

def downgrade():
 op.drop_column('users','email')
 op.drop_column('users','name')
