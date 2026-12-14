"""Cash movements recorded independently of Amazon operating figures."""
import base64
import binascii
import json
from collections import defaultdict
from datetime import date, datetime, time, timezone
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from typing import Annotated, Literal
from uuid import UUID
import re
import warnings
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from PIL import Image, ImageOps
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import case, false, func, or_, select, text, true, union_all
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased, defer

from .auth import principal
from .db import Session
from .enterprise_ledger_models import EnterpriseAccountNumber as AccountNumber
from .enterprise_ledger_models import EnterpriseBook as Book, EnterpriseCompany as Company
from .enterprise_ledger_models import EnterpriseEntry as Entry, EnterpriseReceipt as Receipt
from .permissions import can, require
from .products import audit
from .store_credentials import StoreCredential, cipher, encode

router = APIRouter(prefix='/api/enterprise-ledger')
Money = Annotated[Decimal, Field(max_digits=18, decimal_places=2)]
PositiveMoney = Annotated[Money, Field(gt=0)]
Name = Annotated[str, Field(min_length=1, max_length=120)]
EntryKind = Literal['income', 'expense', 'transfer', 'exchange']


def local_time(value: time):
    if value.tzinfo is not None:
        raise ValueError('请输入当地时间')
    return value


LocalTime = Annotated[time, AfterValidator(local_time)]


class Body(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class CompanyBody(Body):
    name: Name
    store: str = Field(min_length=1, max_length=80)
    license_number: str = Field(default='', max_length=80)
    address: str = Field(default='', max_length=300)
    legal_representative: str = Field(default='', max_length=100)
    phone: str = Field(default='', max_length=40)
    established_on: date | None = None
    email: str = Field(default='', max_length=254, pattern=r'^(?:[^@\s]+@[^@\s]+\.[^@\s]+)?$')
    platform_phone: str = Field(default='', max_length=40)
    business_scope: str = Field(default='', max_length=3000)
    registered_capital: Annotated[Decimal, Field(ge=0, max_digits=18, decimal_places=2)] | None = None


class BookBody(Body):
    company_id: int = Field(gt=0)
    name: Name
    currency: str = Field(pattern=r'^[A-Z]{3}$')
    opening_balance: Money = Decimal(0)


class CurrencyBalance(Body):
    currency: str = Field(pattern=r'^[A-Z]{3}$')
    opening_balance: Money = Decimal(0)


class AccountBody(Body):
    company_id: int = Field(gt=0)
    name: Name
    balances: list[CurrencyBalance] = Field(min_length=1)
    account_number: str | None = Field(default=None, max_length=100)


class AccountMatch(Body):
    book_id: int = Field(gt=0)
    account_number: str = Field(min_length=1, max_length=100)


class EntryFields(Body):
    book_id: int = Field(gt=0)
    to_book_id: int | None = Field(default=None, gt=0)
    kind: EntryKind
    posted_on: date
    posted_time: LocalTime | None = None
    received_on: date | None = None
    received_time: LocalTime | None = None
    amount: PositiveMoney
    received_amount: PositiveMoney | None = None
    counterparty: str = Field(default='', max_length=120)
    category: str = Field(min_length=1, max_length=60)
    note: str = Field(default='', max_length=500)
    is_public: StrictBool = False


class EntryBody(EntryFields):
    request_id: UUID


class EntryEdit(EntryFields):
    revision: str = Field(pattern=r'^[a-f0-9]{64}$')
    remove_receipt_ids: list[Annotated[int, Field(gt=0)]] = Field(default_factory=list, max_length=12)


class EntryDetails(Body):
    counterparty: str = Field(default='', max_length=120)
    category: str = Field(min_length=1, max_length=60)
    note: str = Field(default='', max_length=500)
    is_public: StrictBool


class EntryReconciliation(Body):
    ids: list[Annotated[int, Field(gt=0)]] = Field(min_length=1, max_length=100)


class ReceiptConfirmation(Body):
    received_on: date
    received_time: LocalTime | None = None


class ReceiptImage(Body):
    content: str = Field(min_length=1, max_length=11_184_812)


def today():
    return datetime.now(ZoneInfo('Asia/Shanghai')).date()


def flush_named(db):
    try:
        db.flush()
    except IntegrityError as exc:
        if getattr(exc.orig, 'sqlstate', None) != '23505':
            raise
        raise HTTPException(409, '同名企业或账本已存在') from exc


def company_scope():
    user = principal.get()
    return true() if user['is_admin'] else Company.id.in_(user.get('company_ids', []))


def require_company(db, company_id):
    company = db.scalar(
        select(Company).where(Company.id == company_id, company_scope()).with_for_update(read=True)
    )
    if company is None:
        raise HTTPException(404, '企业或账本不存在')
    return company


@router.get('/public-companies')
def public_companies():
    require('enterprise-ledger.public')
    with Session() as db:
        companies = db.execute(
            select(Company.id, Company.name)
            .where(select(Entry.id).join(Book, Book.id == Entry.book_id).where(
                Book.company_id == Company.id, Entry.is_public.is_(True)
            ).exists())
            .order_by(Company.name, Company.id)
        )
        return [{'id': identifier, 'name': name} for identifier, name in companies]


def normalized_account_number(value):
    number = re.sub(r'[\s-]+', '', value).upper()
    if not re.fullmatch(r'[0-9A-Z]{6,50}', number):
        raise HTTPException(422, '请输入完整账号，支持数字和字母')
    return number


def account_numbers(db, company_id):
    return db.scalars(select(AccountNumber).where(AccountNumber.company_id == company_id))


def matching_account_number(db, company_id, number, *, except_name=None):
    candidates = [item for item in account_numbers(db, company_id) if item.name != except_name]
    if not candidates:
        return None
    decrypt = cipher().decrypt
    return next((item for item in candidates if decrypt(item.encrypted_number).decode() == number), None)


@router.post('/match-account')
def match_account(body: AccountMatch):
    number = normalized_account_number(body.account_number)
    with Session() as db:
        source = db.scalar(
            select(Book).join(Company, Company.id == Book.company_id)
            .where(Book.id == body.book_id, company_scope())
        )
        if source is None:
            raise HTTPException(404, '账本不存在')
        matched = matching_account_number(db, source.company_id, number)
        if matched is None:
            return {'book_id': None}
        if matched.name == source.name:
            raise HTTPException(422, '对方账号与当前账本相同')
        wallet = db.scalar(select(Book).where(
            Book.company_id == source.company_id, Book.name == matched.name, Book.currency == source.currency
        ))
        if wallet is None:
            raise HTTPException(422, '已匹配内部账户，但币种不同，请按实际换汇和转账分别记账')
        return {'book_id': wallet.id, 'name': wallet.name}


@router.get('/overview')
def overview():
    source = select(
        Entry.book_id.label('book_id'),
        case((Entry.kind == 'income', Entry.amount), else_=-Entry.amount).label('delta'),
    )
    destination = select(Entry.to_book_id.label('book_id'), Entry.received_amount.label('delta')).where(
        Entry.received_on.is_not(None)
    )
    movements = union_all(source, destination).subquery()
    net = select(movements.c.book_id, func.sum(movements.c.delta).label('amount')).group_by(
        movements.c.book_id
    ).subquery()
    with Session() as db:
        companies = [
            {'id': company.id, 'name': company.name, 'store': company.store}
            for company in db.scalars(select(Company).where(company_scope()).order_by(Company.name, Company.id))
        ]
        rows = db.execute(
            select(
                Book, Book.opening_balance + func.coalesce(net.c.amount, 0),
                select(Entry.id).where(or_(Entry.book_id == Book.id, Entry.to_book_id == Book.id)).exists(),
            ).join(Company, Company.id == Book.company_id).outerjoin(net, net.c.book_id == Book.id)
            .where(company_scope()).order_by(Book.company_id, Book.id)
        )
        hints = {}
        if principal.get()['is_admin']:
            hints = {(company_id, name): '•••• ' + last_four for company_id, name, last_four in db.execute(
                select(AccountNumber.company_id, AccountNumber.name, AccountNumber.last_four)
            )}
        return {'companies': companies, 'books': [
            {'id': b.id, 'company_id': b.company_id, 'name': b.name, 'currency': b.currency,
             'opening_balance': str(b.opening_balance), 'balance': str(balance) if can(principal.get(), 'enterprise-ledger') else None, 'has_entries': has_entries,
             **({'account_hint': hints.get((b.company_id, b.name))} if principal.get()['is_admin'] else {})}
            for b, balance, has_entries in rows
        ]}


@router.get('/settings/companies')
def company_profiles():
    with Session() as db:
        return [
            {'id': company.id, 'name': company.name, 'store': company.store,
             **decode_registration(company)}
            for company in db.scalars(select(Company).where(company_scope()).order_by(Company.name, Company.id))
        ]


def decode_registration(company):
    if not company.encrypted_registration:
        return {}
    return json.loads(cipher().decrypt(company.encrypted_registration.encode()))


@router.post('/settings/companies')
@router.post('/settings/companies/{identifier}')
def save_company(body: CompanyBody, identifier: int | None = None):
    with Session.begin() as db:
        user = principal.get()
        if identifier is None and not user['is_admin']:
            raise HTTPException(403, '只有管理员可以新增企业')
        if not user['is_admin'] and body.store not in user['stores']:
            raise HTTPException(403, '没有此店铺的访问权限')
        if db.get(StoreCredential, body.store) is None:
            raise HTTPException(422, '请选择有效的店铺')
        company = Company() if identifier is None else db.scalar(
            select(Company).where(Company.id == identifier, company_scope()).with_for_update()
        )
        if company is None:
            raise HTTPException(404, '企业不存在')
        company.name = body.name
        company.store = body.store
        registration = body.model_dump(mode='json', exclude_unset=True, exclude={'name', 'store'})
        if registration:
            company.encrypted_registration = encode({**decode_registration(company), **registration})
        db.add(company)
        flush_named(db)
        audit(db, 'enterprise_company_save', company.id, {'store': company.store, 'fields': sorted(registration)})
        return {'id': company.id}


@router.post('/settings/books')
@router.post('/settings/books/{identifier}')
def save_book(body: BookBody, identifier: int | None = None):
    require_book_admin()
    with Session.begin() as db:
        lock_book_settings(db)
        book = Book() if identifier is None else db.get(Book, identifier, with_for_update=True)
        if book is None:
            raise HTTPException(404, '账本不存在')
        require_company(db, body.company_id)
        if identifier is not None:
            require_company(db, book.company_id)
            if (book.company_id, book.name) != (body.company_id, body.name) and db.get(
                AccountNumber, (book.company_id, book.name)
            ) is not None:
                raise HTTPException(409, '请在账本设置中编辑该账户')
        if identifier is not None and any(
            getattr(book, field) != getattr(body, field) for field in ('company_id', 'currency', 'opening_balance')
        ):
            used = db.scalar(select(Entry.id).where(or_(Entry.book_id == identifier, Entry.to_book_id == identifier)).limit(1))
            if used is not None:
                raise HTTPException(409, '已有流水的账本只可修改名称')
        for field, value in body.model_dump().items():
            setattr(book, field, value)
        db.add(book)
        flush_named(db)
        audit(db, 'enterprise_book_save', book.id, body.model_dump(mode='json'))
        return {'id': book.id}


def lock_book_settings(db):
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('enterprise-book-settings'))"))


def account_books(anchor):
    return select(Book).where(Book.company_id == anchor.company_id, Book.name == anchor.name)


def save_account_number(db, anchor, body):
    old_key = (anchor.company_id, anchor.name) if anchor is not None else None
    new_key = (body.company_id, body.name)
    existing = db.get(AccountNumber, old_key) if old_key is not None else None
    requested = body.account_number
    if requested is None and (existing is None or old_key == new_key):
        return False
    if requested == '':
        if existing is not None:
            db.delete(existing)
            return True
        return False

    if requested is not None:
        number = normalized_account_number(requested)
        encrypted = cipher().encrypt(number.encode())
        last_four = number[-4:]
    else:
        encrypted = existing.encrypted_number
        number = cipher().decrypt(encrypted).decode()
        last_four = existing.last_four

    if matching_account_number(db, body.company_id, number,
                               except_name=old_key[1] if old_key and old_key[0] == body.company_id else None):
        raise HTTPException(409, '该账号已绑定同一企业下的另一个账本')
    if existing is None or old_key != new_key:
        if existing is not None:
            db.delete(existing)
        db.add(AccountNumber(company_id=body.company_id, name=body.name, encrypted_number=encrypted, last_four=last_four))
    else:
        existing.encrypted_number = encrypted
        existing.last_four = last_four
    return True


def require_book_admin():
    if not principal.get()['is_admin']:
        raise HTTPException(403, '只有管理员可以管理账本')


@router.post('/settings/accounts')
@router.post('/settings/accounts/{identifier}')
def save_account(body: AccountBody, identifier: int | None = None):
    require_book_admin()
    balances = {balance.currency: balance.opening_balance for balance in body.balances}
    if len(balances) != len(body.balances):
        raise HTTPException(422, '同一账本内的币种不能重复')

    with Session.begin() as db:
        lock_book_settings(db)
        anchor = db.get(Book, identifier) if identifier is not None else None
        if identifier is not None and anchor is None:
            raise HTTPException(404, '账本不存在')
        wallets = list(db.scalars(account_books(anchor).order_by(Book.id).with_for_update())) if anchor else []
        require_company(db, body.company_id)
        if anchor is not None:
            require_company(db, anchor.company_id)
        same_account = anchor is not None and (anchor.company_id, anchor.name) == (body.company_id, body.name)
        if not same_account and db.scalar(
            select(Book.id).where(Book.company_id == body.company_id, Book.name == body.name).limit(1)
        ) is not None:
            raise HTTPException(409, '该企业下已有同名账本，请在原账本中添加币种')

        existing = {wallet.currency: wallet for wallet in wallets}
        if existing.keys() - balances.keys():
            raise HTTPException(409, '已有币种须保留')
        if wallets:
            wallet_ids = [wallet.id for wallet in wallets]
            incoming_ids = select(Entry.to_book_id).where(Entry.to_book_id.in_(wallet_ids))
            outgoing_ids = select(Entry.book_id).where(Entry.book_id.in_(wallet_ids))
            used_ids = set(db.scalars(outgoing_ids.union(incoming_ids)))
            if used_ids and body.company_id != anchor.company_id:
                raise HTTPException(409, '已有流水的账本不可更改所属企业')
            if any(wallet.id in used_ids and wallet.opening_balance != balances[wallet.currency] for wallet in wallets):
                raise HTTPException(409, '已有流水的币种不可更改期初余额')

        account_number_changed = save_account_number(db, anchor, body)
        for currency, opening_balance in balances.items():
            wallet = existing.get(currency)
            if wallet is None:
                wallet = Book(currency=currency)
                db.add(wallet)
                wallets.append(wallet)
            wallet.company_id = body.company_id
            wallet.name = body.name
            wallet.opening_balance = opening_balance
        flush_named(db)
        account_id = min(wallet.id for wallet in wallets)
        details = body.model_dump(mode='json', exclude={'account_number'})
        if account_number_changed:
            details['account_number_changed'] = True
        audit(db, 'enterprise_account_save', account_id, details)
        return {'id': account_id}


def get_entry(db, identifier, *, allow_reconciled=False):
    entry = db.get(Entry, identifier, with_for_update=True)
    if entry is None:
        raise HTTPException(404, '流水不存在')
    require_company(db, db.get(Book, entry.book_id).company_id)
    if entry.reconciled_at is not None and not allow_reconciled:
        raise HTTPException(409, '流水已核算，不能修改')
    return entry


def validate_receipt_time(posted_on, posted_time, received_on, received_time):
    if received_time is not None and (
        received_on is None or (received_on == posted_on and posted_time is not None and received_time < posted_time)
    ):
        raise HTTPException(422, '请填写有效的到账日期，到账时间不能早于转出时间')


def validate_entry(body, books):
    if body.posted_on > today():
        raise HTTPException(422, '流水日期不能晚于今天')
    if body.book_id not in books:
        raise HTTPException(404, '账本不存在')
    if body.kind in ('income', 'expense'):
        if any(value is not None for value in (body.to_book_id, body.received_on, body.received_amount, body.received_time)):
            raise HTTPException(422, '普通收入和支出只涉及一个账本')
        return None

    if body.counterparty:
        raise HTTPException(422, '转账或换汇的对方账户由关联账本确定')
    source = books[body.book_id]
    target = books.get(body.to_book_id)
    if not target or target.id == source.id or target.company_id != source.company_id:
        raise HTTPException(422, '请选择同一企业下的另一个账本')
    if body.received_on and not body.posted_on <= body.received_on <= today():
        raise HTTPException(422, '到账日期须在转出日至今天之间')
    validate_receipt_time(body.posted_on, body.posted_time, body.received_on, body.received_time)
    if body.kind == 'transfer':
        if source.currency != target.currency or body.received_amount not in (None, body.amount):
            raise HTTPException(422, '同币种转账的转出金额和到账金额须一致')
        return body.amount
    if source.currency == target.currency or body.received_amount is None or body.received_on is None:
        raise HTTPException(422, '换汇需选择不同币种账本，并填写实际到账金额和到账日期')
    return body.received_amount


@router.post('/entries')
def create_entry(body: EntryBody):
    actor = principal.get()['username']
    payload = body.model_dump(mode='json')
    if not body.counterparty:
        payload.pop('counterparty')
    for field in ('posted_time', 'received_time'):
        if payload[field] is None:
            payload.pop(field)
    request_id = str(body.request_id)
    with Session.begin() as db:
        db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'), {'key': 'enterprise-entry:' + request_id})
        prior = db.scalar(select(Entry).where(Entry.request_id == request_id))
        if prior is not None:
            require_company(db, db.get(Book, prior.book_id).company_id)
            audit_payload = db.scalar(select_audit_payload(prior.id))
            if prior.actor != actor or audit_payload != payload:
                raise HTTPException(409, '该请求编号已使用')
            return {'id': prior.id}
        ids = [body.book_id] + ([body.to_book_id] if body.to_book_id is not None else [])
        books = {row.id: row for row in db.scalars(select(Book).where(Book.id.in_(ids)).order_by(Book.id).with_for_update())}
        for company_id in sorted({book.company_id for book in books.values()}):
            require_company(db, company_id)
        received_amount = validate_entry(body, books)
        entry = Entry(**body.model_dump(exclude={'request_id', 'received_amount'}), request_id=request_id,
                      received_amount=received_amount, actor=actor)
        db.add(entry)
        db.flush()
        audit(db, 'enterprise_entry_create', entry.id, payload)
        return {'id': entry.id}


def select_audit_payload(identifier):
    from .models import AccessAudit

    return select(AccessAudit.detail).where(
        AccessAudit.action == 'enterprise_entry_create', AccessAudit.target == str(identifier)
    ).limit(1)


def entry_fields(entry):
    return EntryFields.model_validate(entry, from_attributes=True)


def entry_revision(fields):
    return sha256(fields.model_dump_json().encode()).hexdigest()


@router.post('/entries/{identifier}/edit')
def edit_entry(identifier: int, body: EntryEdit):
    with Session.begin() as db:
        current = db.execute(select(Entry.book_id, Entry.to_book_id).where(Entry.id == identifier)).one_or_none()
        if current is None:
            raise HTTPException(404, '流水不存在')
        ids = {value for value in (*current, body.book_id, body.to_book_id) if value is not None}
        books = {
            book.id: book for book in db.scalars(
                select(Book).where(Book.id.in_(ids)).order_by(Book.id).with_for_update()
            )
        }
        entry = get_entry(db, identifier)
        if (entry.book_id, entry.to_book_id) != tuple(current):
            raise HTTPException(409, '流水已被修改，请刷新后重试')
        before = entry_fields(entry)
        if entry_revision(before) != body.revision:
            raise HTTPException(409, '流水已被修改，请刷新后重试')
        if body.book_id not in books or (body.to_book_id is not None and body.to_book_id not in books):
            raise HTTPException(404, '账本不存在')
        company_ids = {books[book_id].company_id for book_id in (body.book_id, body.to_book_id) if book_id is not None}
        for company_id in sorted(company_ids):
            require_company(db, company_id)
        values = body.model_dump(exclude={'revision', 'remove_receipt_ids'})
        values['received_amount'] = validate_entry(body, books)
        after = EntryFields.model_validate(values)

        removed = sorted(set(body.remove_receipt_ids))
        if removed:
            receipts = list(db.scalars(select(Receipt).options(defer(Receipt.data)).where(
                Receipt.entry_id == identifier, Receipt.id.in_(removed)
            )))
            if len(receipts) != len(removed):
                raise HTTPException(409, '凭证已变更，请刷新后重试')
            for receipt in receipts:
                db.delete(receipt)

        if before != after or removed:
            for field, value in values.items():
                setattr(entry, field, value)
            audit(db, 'enterprise_entry_edit', identifier, {
                'before': before.model_dump(mode='json'), 'after': after.model_dump(mode='json'),
                'removed_receipt_ids': removed,
            })
        return {'id': entry.id}


@router.post('/entries/reconcile')
def reconcile_entries(body: EntryReconciliation):
    require('enterprise-ledger', 'reconcile')
    with Session.begin() as db:
        entries = [get_entry(db, identifier, allow_reconciled=True) for identifier in sorted(set(body.ids))]
        reconciled_at = datetime.now(timezone.utc)
        changed = 0
        for entry in entries:
            if entry.reconciled_at is None:
                entry.reconciled_at = reconciled_at
                audit(db, 'enterprise_entry_reconcile', entry.id, {'reconciled_at': reconciled_at.isoformat()})
                changed += 1
        return {'changed': changed}


@router.post('/entries/{identifier}/details')
def update_entry(identifier: int, body: EntryDetails):
    with Session.begin() as db:
        entry = get_entry(db, identifier)
        after = body.model_dump(exclude_unset=True)
        if entry.to_book_id and after.get('counterparty'):
            raise HTTPException(422, '转账或换汇的对方账户由关联账本确定')
        before = {field: getattr(entry, field) for field in after}
        if before != after:
            for field, value in after.items():
                setattr(entry, field, value)
            audit(db, 'enterprise_entry_details', identifier, {'before': before, 'after': after})
        return {'id': entry.id}


@router.post('/entries/{identifier}/receive')
def receive_transfer(identifier: int, body: ReceiptConfirmation):
    with Session.begin() as db:
        entry = get_entry(db, identifier)
        if entry.kind != 'transfer' or not entry.posted_on <= body.received_on <= today():
            raise HTTPException(422, '到账日期须在转出日至今天之间，且流水为转账')
        validate_receipt_time(entry.posted_on, entry.posted_time, body.received_on, body.received_time)
        if entry.received_on and (entry.received_on != body.received_on or (
            entry.received_time is not None and body.received_time not in (None, entry.received_time)
        )):
            raise HTTPException(409, '转账已确认到账')
        if entry.received_on is None or (entry.received_time is None and body.received_time is not None):
            entry.received_on = body.received_on
            entry.received_time = body.received_time
            audit(db, 'enterprise_transfer_receive', identifier, body.model_dump(mode='json'))
        return {'id': entry.id}


def receipt_dict(image):
    return {'id': image.id, 'url': f'/api/enterprise-ledger/receipts/{image.id}'}


@router.get('/entries')
def entries(
    book_id: int | None = Query(default=None, gt=0), public_only: bool = False,
    company_id: int | None = Query(default=None, gt=0), start: date | None = None, end: date | None = None,
    page: int = Query(default=1, ge=1), page_size: int = Query(default=25, ge=1, le=100),
    account_id: int | None = Query(default=None, gt=0), kind: EntryKind | None = None,
    category: str = Query(default='', max_length=60),
    payer: str = Query(default='', max_length=120), payee: str = Query(default='', max_length=120),
    date_order: Literal['asc', 'desc'] = 'desc',
    company_ids: list[Annotated[int, Field(gt=0)]] | None = Query(default=None),
):
    if public_only:
        require('enterprise-ledger.public')
        if book_id is not None or account_id is not None:
            raise HTTPException(422, '公共支出请按企业筛选')
    else:
        require('enterprise-ledger')
    if book_id is not None and account_id is not None:
        raise HTTPException(422, '请只指定一个账本筛选条件')
    if start and end and start > end:
        raise HTTPException(422, '开始日期不能晚于结束日期')

    date_column = Entry.posted_on
    time_column = Entry.posted_time
    conditions = [Entry.is_public.is_(True) if public_only else company_scope()]
    if account_id is not None:
        anchor = Book.__table__.alias('account_anchor')
        wallet = Book.__table__.alias('account_wallet')
        wallet_ids = select(wallet.c.id).join(
            anchor, (wallet.c.company_id == anchor.c.company_id) & (wallet.c.name == anchor.c.name)
        ).where(anchor.c.id == account_id)
        outgoing = Entry.book_id.in_(wallet_ids)
        incoming = Entry.to_book_id.in_(wallet_ids)
        conditions.append(or_(outgoing, incoming))
        received = incoming & ~outgoing & Entry.received_on.is_not(None)
        date_column = case((received, Entry.received_on), else_=Entry.posted_on)
        time_column = case((received, Entry.received_time), else_=Entry.posted_time)
    elif book_id is not None:
        conditions.append(or_(Entry.book_id == book_id, Entry.to_book_id == book_id))
        received = (Entry.to_book_id == book_id) & Entry.received_on.is_not(None)
        date_column = case((received, Entry.received_on), else_=Entry.posted_on)
        time_column = case((received, Entry.received_time), else_=Entry.posted_time)
    if company_id is not None:
        conditions.append(Book.company_id == company_id)
    if company_ids:
        conditions.append(Book.company_id.in_(company_ids))
    if start:
        conditions.append(date_column >= start)
    if end:
        conditions.append(date_column <= end)
    if category.strip():
        conditions.append(Entry.category.icontains(category.strip(), autoescape=True))

    target = aliased(Book)
    if payer.strip():
        payer_name = case((Entry.kind == 'income', Entry.counterparty), else_=Book.name)
        conditions.append(payer_name.icontains(payer.strip(), autoescape=True))
    if payee.strip():
        payee_name = case((Entry.to_book_id.is_not(None), target.name), (Entry.kind == 'income', Book.name),
                          else_=Entry.counterparty)
        conditions.append(payee_name.icontains(payee.strip(), autoescape=True))
    row_conditions = [*conditions, Entry.kind == kind] if kind else conditions
    matching = (
        select(Entry, date_column.label('display_date'), time_column.label('display_time'), Company.name, Company.id, Book.name, Book.currency,
               target.name, target.currency)
        .join(Book, Book.id == Entry.book_id).join(Company, Company.id == Book.company_id)
        .outerjoin(target, target.id == Entry.to_book_id).where(*row_conditions)
    )
    user = principal.get()
    with Session() as db:
        type_counts = dict(db.execute(
            select(Entry.kind, func.count()).join(Book, Book.id == Entry.book_id)
            .join(Company, Company.id == Book.company_id).outerjoin(target, target.id == Entry.to_book_id)
            .where(*conditions).group_by(Entry.kind)
        ).all())
        total = type_counts.get(kind, 0) if kind else sum(type_counts.values())
        if date_order == 'asc':
            ordering = (date_column.asc(), time_column.asc().nulls_last(), Entry.id.asc())
        else:
            ordering = (date_column.desc(), time_column.desc().nulls_last(), Entry.id.desc())
        records = db.execute(
            matching.order_by(*ordering).offset((page - 1) * page_size).limit(page_size)
        ).all()
        images = defaultdict(list)
        for pic in db.scalars(select(Receipt).options(defer(Receipt.data)).where(
            Receipt.entry_id.in_([row[0].id for row in records])
        ).order_by(Receipt.id)):
            images[pic.entry_id].append(receipt_dict(pic))
        rows = [{
            'id': e.id, 'book_id': e.book_id, 'to_book_id': e.to_book_id, 'kind': e.kind,
            'posted_on': e.posted_on, 'received_on': e.received_on, 'date': display_date,
            'posted_time': e.posted_time, 'received_time': e.received_time, 'time': display_time,
            'amount': str(e.amount), 'received_amount': str(e.received_amount) if e.received_amount is not None else None,
            'counterparty': e.counterparty, 'category': e.category, 'note': e.note, 'is_public': e.is_public, 'actor': e.actor,
            'company_name': company_name, 'book_name': book_name, 'currency': currency,
            'to_book_name': target_name, 'to_currency': target_currency,
            'reconciled_at': e.reconciled_at,
            'reconcilable': e.reconciled_at is None and can(user, 'enterprise-ledger', 'reconcile')
            and (user['is_admin'] or row_company_id in user.get('company_ids', [])),
            'editable': e.reconciled_at is None and can(user, 'enterprise-ledger', 'operate')
            and (user['is_admin'] or row_company_id in user.get('company_ids', [])),
            'receipts': images[e.id], 'revision': entry_revision(entry_fields(e)),
        } for e, display_date, display_time, company_name, row_company_id, book_name, currency, target_name, target_currency in records]
        summary = []
        if public_only:
            # Transfers and exchanges appear in the list when tagged but aren't expenses.
            expense = case((Entry.kind == 'expense', Entry.amount), else_=0)
            income = case((Entry.kind == 'income', Entry.amount), else_=0)
            groups = db.execute(
                select(Entry.category, Book.currency, func.sum(expense), func.sum(income))
                .join(Book, Book.id == Entry.book_id).outerjoin(target, target.id == Entry.to_book_id)
                .where(*row_conditions, Entry.kind.in_(('income', 'expense')))
                .group_by(Entry.category, Book.currency).order_by(Book.currency, Entry.category)
            )
            summary = [{'category': category, 'currency': currency, 'expense': str(spent),
                        'income': str(received), 'net': str(spent-received)}
                       for category, currency, spent, received in groups]
        return {'rows': rows, 'total': total, 'summary': summary, 'type_counts': type_counts}


@router.post('/entries/{identifier}/receipts')
def add_receipt(identifier: int, body: ReceiptImage):
    try:
        raw = base64.b64decode(body.content, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise HTTPException(422, '图片内容无效') from exc
    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(413, '每张图片不能超过 8 MB')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as image:
                if image.format not in ('JPEG', 'PNG', 'WEBP') or image.width * image.height > 25_000_000:
                    raise ValueError('unsupported image')
                image.load()
                image = ImageOps.exif_transpose(image).convert('RGB')
                image.thumbnail((2400, 2400))
                out = BytesIO()
                image.save(out, 'WEBP', quality=92)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
        raise HTTPException(422, '请选择有效的 JPG、PNG 或 WebP 图片') from exc
    with Session.begin() as db:
        get_entry(db, identifier)
        if db.scalar(select(func.count()).select_from(Receipt).where(Receipt.entry_id == identifier)) >= 12:
            raise HTTPException(422, '每笔流水最多可上传 12 张凭证')
        receipt = Receipt(entry_id=identifier, data=out.getvalue())
        db.add(receipt)
        db.flush()
        audit(db, 'enterprise_entry_receipt', identifier, {'receipt_id': receipt.id})
        return receipt_dict(receipt)


@router.get('/receipts/{identifier}')
def receipt_image(identifier: int):
    with Session() as db:
        user = principal.get()
        visibility = company_scope() if can(user, 'enterprise-ledger') else false()
        if can(user, 'enterprise-ledger.public'):
            visibility = or_(visibility, Entry.is_public.is_(True))
        receipt = db.scalar(
            select(Receipt).join(Entry, Entry.id == Receipt.entry_id).join(Book, Book.id == Entry.book_id)
            .join(Company, Company.id == Book.company_id).where(Receipt.id == identifier, visibility)
        )
        if receipt is None:
            raise HTTPException(404, '凭证不存在')
        return Response(receipt.data, media_type='image/webp')
