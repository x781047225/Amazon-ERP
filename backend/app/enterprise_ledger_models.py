"""Company cashbooks and their private supporting receipts."""
from sqlalchemy import Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, LargeBinary, Numeric, String, Text, Time, UniqueConstraint
from .db import Base


class EnterpriseCompany(Base):
    __tablename__ = 'enterprise_companies'

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False, unique=True)
    store = Column(String(80), index=True)
    encrypted_registration = Column(Text)


class EnterpriseBook(Base):
    __tablename__ = 'enterprise_books'
    __table_args__ = (UniqueConstraint('company_id', 'name', 'currency', name='uq_enterprise_book_name'),)

    id = Column(Integer, primary_key=True)
    company_id = Column(Integer, ForeignKey('enterprise_companies.id'), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    currency = Column(String(3), nullable=False)
    opening_balance = Column(Numeric(18, 2), nullable=False)


class EnterpriseAccountNumber(Base):
    __tablename__ = 'enterprise_account_numbers'

    company_id = Column(Integer, ForeignKey('enterprise_companies.id'), primary_key=True)
    name = Column(String(120), primary_key=True)
    encrypted_number = Column(LargeBinary, nullable=False)
    last_four = Column(String(4), nullable=False)


class EnterpriseEntry(Base):
    __tablename__ = 'enterprise_entries'
    __table_args__ = (
        CheckConstraint('amount > 0', name='ck_enterprise_entry_amount'),
        CheckConstraint(
            "(kind IN ('income', 'expense') AND to_book_id IS NULL AND received_amount IS NULL AND received_on IS NULL) OR "
            "(kind IN ('transfer', 'exchange') AND to_book_id IS NOT NULL AND to_book_id <> book_id "
            "AND received_amount IS NOT NULL AND received_amount > 0)",
            name='ck_enterprise_entry_kind',
        ),
        CheckConstraint('received_on IS NULL OR received_on >= posted_on', name='ck_enterprise_entry_received_on'),
        CheckConstraint(
            'received_time IS NULL OR (received_on IS NOT NULL AND '
            '(received_on > posted_on OR posted_time IS NULL OR received_time >= posted_time))',
            name='ck_enterprise_entry_received_time',
        ),
    )

    id = Column(Integer, primary_key=True)
    request_id = Column(String(36), nullable=False, unique=True)
    book_id = Column(Integer, ForeignKey('enterprise_books.id'), nullable=False, index=True)
    to_book_id = Column(Integer, ForeignKey('enterprise_books.id'), index=True)
    kind = Column(String(8), nullable=False)
    posted_on = Column(Date, nullable=False)
    received_on = Column(Date)
    posted_time = Column(Time)
    received_time = Column(Time)
    amount = Column(Numeric(18, 2), nullable=False)
    received_amount = Column(Numeric(18, 2))
    counterparty = Column(String(120), nullable=False, default='', server_default='')
    category = Column(String(60), nullable=False)
    note = Column(String(500), nullable=False)
    is_public = Column(Boolean, nullable=False, index=True)
    actor = Column(String(80), nullable=False)
    reconciled_at = Column(DateTime(timezone=True))


class EnterpriseReceipt(Base):
    __tablename__ = 'enterprise_receipts'

    id = Column(Integer, primary_key=True)
    entry_id = Column(Integer, ForeignKey('enterprise_entries.id'), nullable=False, index=True)
    data = Column(LargeBinary, nullable=False)
