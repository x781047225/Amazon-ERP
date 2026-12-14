"""Separate encrypted monthly payroll inputs from employee-visible payslips."""
import sqlalchemy as sa
from alembic import op

revision = '0079'
down_revision = '0078'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('enterprise_payroll_drafts',
        sa.Column('employee_id', sa.Integer(), sa.ForeignKey('enterprise_employees.id'), primary_key=True),
        sa.Column('month', sa.String(7), primary_key=True),
        sa.Column('encrypted', sa.Text(), nullable=False))


def downgrade():
    op.drop_table('enterprise_payroll_drafts')
