"""Private employee records and monthly HR documents."""
from sqlalchemy import Column, Date, ForeignKey, Integer, LargeBinary, String, Text

from .db import Base


class EnterpriseEmployee(Base):
    __tablename__ = 'enterprise_employees'
    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey('enterprise_companies.id'), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='SET NULL'), unique=True)
    encrypted = Column(Text, nullable=False)


class EnterpriseAttendance(Base):
    __tablename__ = 'enterprise_attendance'
    employee_id = Column(Integer, ForeignKey('enterprise_employees.id'), primary_key=True)
    work_date = Column(Date, primary_key=True)
    encrypted = Column(Text, nullable=False)


class EnterprisePayslip(Base):
    __tablename__ = 'enterprise_payslips'
    employee_id = Column(Integer, ForeignKey('enterprise_employees.id'), primary_key=True)
    month = Column(String(7), primary_key=True)
    encrypted = Column(LargeBinary, nullable=False)
    encrypted_details = Column(Text)


class EnterpriseContribution(Base):
    __tablename__ = 'enterprise_contributions'
    employee_id = Column(Integer, ForeignKey('enterprise_employees.id'), primary_key=True)
    month = Column(String(7), primary_key=True)
    encrypted = Column(Text, nullable=False)


class EnterprisePayrollDraft(Base):
    __tablename__ = 'enterprise_payroll_drafts'
    employee_id = Column(Integer, ForeignKey('enterprise_employees.id'), primary_key=True)
    month = Column(String(7), primary_key=True)
    encrypted = Column(Text, nullable=False)
