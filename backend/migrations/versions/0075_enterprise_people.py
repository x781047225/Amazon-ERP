"""Create private enterprise employee, attendance, payslip and contribution tables."""
from alembic import op
import sqlalchemy as sa

revision = '0075'
down_revision = '0074'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'enterprise_employees',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('company_id', sa.Integer(), sa.ForeignKey('enterprise_companies.id'), nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), unique=True),
        sa.Column('encrypted', sa.Text(), nullable=False),
    )
    op.create_index('ix_enterprise_employees_company_id', 'enterprise_employees', ['company_id'])
    for table, period, period_type, data_type in [
        ('enterprise_attendance', 'work_date', sa.Date(), sa.Text()),
        ('enterprise_payslips', 'month', sa.String(7), sa.LargeBinary()),
        ('enterprise_contributions', 'month', sa.String(7), sa.Text()),
    ]:
        op.create_table(
            table,
            sa.Column('employee_id', sa.Integer(), sa.ForeignKey('enterprise_employees.id'), primary_key=True),
            sa.Column(period, period_type, primary_key=True),
            sa.Column('encrypted', data_type, nullable=False),
        )


def downgrade():
    for table in ('enterprise_contributions', 'enterprise_payslips', 'enterprise_attendance', 'enterprise_employees'):
        op.drop_table(table)
