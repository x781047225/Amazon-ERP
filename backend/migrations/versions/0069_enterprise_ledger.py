"""Add independent company cashbooks and private receipt images."""
from alembic import op
import sqlalchemy as sa

revision = '0069'
down_revision = '0068'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'enterprise_companies',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(120), nullable=False, unique=True),
    )
    op.create_table(
        'enterprise_books',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('company_id', sa.Integer(), sa.ForeignKey('enterprise_companies.id'), nullable=False),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('currency', sa.String(3), nullable=False),
        sa.Column('opening_balance', sa.Numeric(18, 2), nullable=False),
        sa.UniqueConstraint('company_id', 'name', 'currency', name='uq_enterprise_book_name'),
    )
    op.create_table(
        'enterprise_entries',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('request_id', sa.String(36), nullable=False, unique=True),
        sa.Column('book_id', sa.Integer(), sa.ForeignKey('enterprise_books.id'), nullable=False),
        sa.Column('to_book_id', sa.Integer(), sa.ForeignKey('enterprise_books.id')),
        sa.Column('kind', sa.String(8), nullable=False),
        sa.Column('posted_on', sa.Date(), nullable=False),
        sa.Column('received_on', sa.Date()),
        sa.Column('amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('received_amount', sa.Numeric(18, 2)),
        sa.Column('category', sa.String(60), nullable=False),
        sa.Column('note', sa.String(500), nullable=False),
        sa.Column('is_public', sa.Boolean(), nullable=False),
        sa.Column('actor', sa.String(80), nullable=False),
        sa.CheckConstraint('amount > 0', name='ck_enterprise_entry_amount'),
        sa.CheckConstraint(
            "(kind IN ('income', 'expense') AND to_book_id IS NULL AND received_amount IS NULL AND received_on IS NULL) OR "
            "(kind IN ('transfer', 'exchange') AND to_book_id IS NOT NULL AND to_book_id <> book_id "
            "AND received_amount IS NOT NULL AND received_amount > 0)",
            name='ck_enterprise_entry_kind',
        ),
        sa.CheckConstraint('received_on IS NULL OR received_on >= posted_on', name='ck_enterprise_entry_received_on'),
    )
    op.create_table(
        'enterprise_receipts',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('entry_id', sa.Integer(), sa.ForeignKey('enterprise_entries.id'), nullable=False),
        sa.Column('data', sa.LargeBinary(), nullable=False),
    )
    for table, columns in (
        ('enterprise_books', ('company_id',)),
        ('enterprise_entries', ('book_id', 'to_book_id', 'is_public')),
        ('enterprise_receipts', ('entry_id',)),
    ):
        for column in columns:
            op.create_index('ix_' + table + '_' + column, table, [column])


def downgrade():
    for table in ('enterprise_receipts', 'enterprise_entries', 'enterprise_books', 'enterprise_companies'):
        op.drop_table(table)
