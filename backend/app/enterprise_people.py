"""Enterprise HR features. Sensitive payloads are encrypted and omitted from audit logs."""
import csv
import hashlib
import json
from calendar import monthrange
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO, StringIO
from typing import Annotated, Literal
from zipfile import ZipFile

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from openpyxl import load_workbook
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from .auth import principal
from .db import Session
from .enterprise_ledger import Company, company_scope, require_company
from .enterprise_people_models import EnterpriseAttendance as Attendance, EnterpriseContribution as Contribution
from .enterprise_people_models import EnterpriseEmployee as Employee, EnterprisePayslip as Payslip
from .enterprise_people_models import EnterprisePayrollDraft as Draft
from .enterprise_payroll import money, compute_payroll, render_pdf
from .models import User
from .products import audit
from .store_credentials import cipher, decode, encode

router = APIRouter(prefix='/api/enterprise-people')
Month = Annotated[str, Field(pattern=r'^[2-9]\d{3}-(0[1-9]|1[0-2])$')]
Money = Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=2)]
Rate = Annotated[Decimal, Field(ge=0, le=100, max_digits=7, decimal_places=4)]


class Body(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Profile(Body):
    company_id: int
    user_id: int | None = None
    name: str = Field(min_length=1, max_length=100)
    gender: Literal['', '男', '女', '其他']
    id_number: str = Field(default='', max_length=40)
    department: Literal['', '仓库', '办公室', '外包'] = ''
    hired_on: date | None = None
    basic_salary: Money | None = None
    bank_card_number: str = Field(default='', max_length=40, pattern=r'^[0-9 ]*$')
    bank_name: str = Field(default='', max_length=120)
    bank_branch: str = Field(default='', max_length=200)
    phone: str = Field(default='', max_length=40)
    address: str = Field(default='', max_length=300)
    email: str = Field(default='', max_length=254, pattern=r'^(?:[^\s@]+@[^\s@]+\.[^\s@]+)?$')


class Punch(Body):
    lunch_out: time | None = None
    lunch_in: time | None = None
    check_in: time | None = None
    check_out: time | None = None
    status: str = Field(default='', max_length=40)
    note: str = Field(default='', max_length=200)


class InsuranceRates(Body):
    pension_employee: Rate | None = Decimal('8')
    pension_company: Rate | None = Decimal('16')
    medical_employee: Rate | None = None
    medical_company: Rate | None = None
    unemployment_employee: Rate | None = Decimal('0.2')
    unemployment_company: Rate | None = Decimal('0.8')
    maternity_company: Rate | None = Decimal('0.5')
    injury_company: Rate | None = Decimal('0.5')

    @field_validator('*', mode='before')
    @classmethod
    def blank_rate(cls, value):
        return None if isinstance(value, str) and not value.strip() else value


def insurance_defaults(tier):
    if not tier:
        return InsuranceRates()
    second = tier == '非深户二档'
    return InsuranceRates(medical_employee='0.5' if second else '2',
                          medical_company='1.5' if second else '6')


@router.get('/contributions/rates')
def contribution_rates():
    return {tier: insurance_defaults(tier).model_dump(mode='json')
            for tier in ('', '深户一档', '非深户一档', '非深户二档')}


class ContributionBody(Body):
    insurance_rates: InsuranceRates | None = None
    medical_base: Money | None = None
    unemployment_base: Money | None = None
    employee_id: int
    month: Month
    computer_number: str = Field(default='', max_length=60)
    social_tier: Literal['', '深户一档', '非深户一档', '非深户二档'] = ''
    social_base: Money | None = None
    housing_base: Money | None = None
    social_employee_rate: Rate | None = None
    social_company_rate: Rate | None = None
    housing_employee_rate: Rate | None = None
    housing_company_rate: Rate | None = None
    paid_on: date | None = None
    note: str = Field(default='', max_length=300)

    @field_validator('social_base','medical_base','unemployment_base','housing_base','social_employee_rate','social_company_rate',
                     'housing_employee_rate','housing_company_rate', mode='before')
    @classmethod
    def blank_amount(cls, value):
        return None if isinstance(value, str) and not value.strip() else value


def employees_query():
    return select(Employee).join(Company).where(company_scope())


def get_employee(db, employee_id, *, lock=False):
    query = employees_query().where(Employee.id == employee_id)
    employee = db.scalar(query.with_for_update(of=Employee) if lock else query)
    if employee is None:
        raise HTTPException(404, '员工不存在或无权访问')
    return employee


def own_employee(db):
    return db.scalar(select(Employee).where(Employee.user_id == principal.get()['id']))


def employee_choices(db, *, include_profile_fields=False, include_legacy_number=False):
    rows = []
    for employee, company, username in db.execute(
        select(Employee, Company.name, User.username).join(Company).outerjoin(User)
        .where(company_scope()).order_by(Employee.id)
    ):
        profile = decode(employee)
        row = dict(id=employee.id, name=profile['name'], company=company, username=username)
        if include_profile_fields:
            row['hired_on'] = profile.get('hired_on')
            row['department'] = profile.get('department', '')
        if include_legacy_number and profile.get('social_number'):
            row['computer_number'] = profile['social_number']
        rows.append(row)
    return rows


@router.get('/employees')
def list_employees():
    with Session() as db:
        return employee_choices(db, include_profile_fields=True)


@router.get('/employees/options')
def employee_options(company_id: int):
    with Session.begin() as db:
        company = require_company(db, company_id)
        users = db.scalars(select(User).where(User.active == 1).order_by(User.username))
        return [dict(id=u.id, username=u.username) for u in users if
                principal.get()['is_admin'] or (not u.is_admin and company.id in u.company_ids)]


@router.get('/employees/companies')
def employee_companies():
    with Session() as db:
        return [dict(id=c.id, name=c.name) for c in db.scalars(select(Company).where(company_scope()).order_by(Company.name))]


@router.get('/employees/{employee_id}')
def employee_profile(employee_id: int):
    with Session() as db:
        employee = get_employee(db, employee_id)
        fields = decode(employee)
        fields.pop('social_number', None)
        return dict(id=employee.id, company_id=employee.company_id, user_id=employee.user_id, **fields)


@router.post('/employees')
@router.post('/employees/{employee_id}')
def save_employee(body: Profile, employee_id: int | None = None):
    try:
        with Session.begin() as db:
            company = require_company(db, body.company_id)
            employee = Employee() if employee_id is None else get_employee(db, employee_id, lock=True)
            if employee_id is not None and employee.company_id != company.id:
                raise HTTPException(409, '已录入员工的所属企业不可更改')
            if body.user_id is not None and body.user_id != employee.user_id:
                user = db.get(User, body.user_id)
                if not user or not user.active or (not principal.get()['is_admin'] and
                                                    (user.is_admin or company.id not in user.company_ids)):
                    raise HTTPException(422, '请选择该企业可绑定的系统账号')
                if employee_id is not None and any(
                    db.scalar(select(model.employee_id).where(model.employee_id == employee_id).limit(1))
                    for model in (Attendance, Payslip)
                ) and not principal.get()['is_admin']:
                    raise HTTPException(403, '已有考勤或工资条的员工须由管理员调整账号绑定')
            if employee_id is not None and body.user_id is None and employee.user_id is not None and not principal.get()['is_admin']:
                raise HTTPException(403, '仅管理员可以解除账号绑定')
            employee.company_id = company.id
            employee.user_id = body.user_id
            fields = decode(employee) if employee_id is not None else {}
            fields.update(body.model_dump(mode='json', exclude={'company_id', 'user_id'}, exclude_unset=employee_id is not None))
            if 'bank_card_number' in fields:
                fields['bank_card_number'] = fields['bank_card_number'].replace(' ', '')
            employee.encrypted = encode(fields)
            db.add(employee)
            db.flush()
            audit(db, 'enterprise_employee_save', employee.id, {})
            return {'id': employee.id}
    except IntegrityError:
        raise HTTPException(409, '此系统账号已绑定员工档案') from None


async def upload_bytes(request, limit):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise HTTPException(413, '上传文件超过大小限制')
        data.extend(chunk)
    if not data:
        raise HTTPException(422, '请选择要上传的文件')
    return bytes(data)


LEGACY_HEADERS = ['员工编号', '日期', '上班时间', '下班时间', '状态', '备注']
HOUR_HEADERS = ['时长/H', '加班时长/H', '缺勤/H']
HOURS_TEMPLATE = LEGACY_HEADERS[:4] + HOUR_HEADERS + LEGACY_HEADERS[4:]
ATTENDANCE_HEADERS = HOURS_TEMPLATE + ['上午下班时间','下午上班时间']


def lunch_credit_seconds(lunch_in):
    if not lunch_in:
        return 0
    if isinstance(lunch_in, str):
        lunch_in = time.fromisoformat(lunch_in)
    returned = lunch_in.hour * 3600 + lunch_in.minute * 60 + lunch_in.second
    return min(1800, max(0, 14 * 3600 - returned))


def payable_overtime(hours: Decimal) -> Decimal:
    return (hours * 2 // 1) / 2 if hours >= 1 else Decimal(0)


OVERTIME_RULE = '加班时长请填 0 或从 1 小时起按半小时递增，如 1、1.5、2'


class InvalidOvertime(ValueError):
    pass


def attendance_hours(punch, hours=None, overtime=None, absence=None):
    def parse(value, default):
        if value is None or not str(value).strip():
            return default
        try:
            number = Decimal(str(value).strip())
        except ArithmeticError:
            raise ValueError from None
        if not number.is_finite() or not 0 <= number <= 24 or number != number.quantize(Decimal('0.01')):
            raise ValueError
        return number

    standard = Decimal(8)
    duration = standard
    if punch.check_in is not None and punch.check_out is not None:
        def seconds(t):
            return t.hour * 3600 + t.minute * 60 + t.second

        elapsed = (seconds(punch.check_out) - seconds(punch.check_in)) % 86400
        worked = max(0, elapsed - 2 * 3600 + lunch_credit_seconds(punch.lunch_in))
        duration = Decimal(worked) / 3600
    actual = parse(hours, duration)
    extra = parse(overtime, payable_overtime(actual - standard))
    if extra != payable_overtime(extra):
        raise InvalidOvertime(OVERTIME_RULE)
    missing = parse(absence, max(standard - actual, Decimal(0)))
    values = {'hours': actual, 'overtime_hours': extra, 'absence_hours': missing}
    return {key: str(value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)) for key, value in values.items()}


def tabular_values(data, form):
    if form == 'csv':
        try:
            decoded = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            decoded = data.decode('gb18030')
        yield from csv.reader(StringIO(decoded))
    else:
        with ZipFile(BytesIO(data)) as archive:
            if sum(member.file_size for member in archive.infolist()) > 32 * 1024 * 1024:
                raise ValueError('Workbook too large')
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
        try:
            yield from workbook.worksheets[0].iter_rows(values_only=True, max_col=len(ATTENDANCE_HEADERS))
        finally:
            workbook.close()


def parse_attendance(data, form, month):
    records = {}
    try:
        iterator = tabular_values(data, form)
        headers = [str(h or '').strip() for h in next(iterator)]
        while headers and not headers[-1]:
            headers.pop()
        if headers not in (ATTENDANCE_HEADERS, HOURS_TEMPLATE, LEGACY_HEADERS):
            raise HTTPException(422, '文件列名或顺序不符，请使用考勤模板')
        for line, row in enumerate(iterator, 2):
            if line > 10001:
                raise HTTPException(422, '每个文件最多导入 10000 行')
            if not any(v is not None and str(v).strip() for v in row):
                continue
            fields = dict(zip(headers, row))
            employee, day, clock_in, clock_out, status, note = (fields.get(key) for key in LEGACY_HEADERS)
            try:
                work_date = day.date() if isinstance(day, datetime) else date.fromisoformat(str(day).strip())
                key = (int(str(employee).strip()), work_date)
                if key[0] <= 0 or key in records or work_date.isoformat()[:7] != month:
                    raise ValueError()
                punch = Punch(check_in=clock_in or None, check_out=clock_out or None,
                              lunch_out=fields.get('上午下班时间') or None,
                              lunch_in=fields.get('下午上班时间') or None,
                              status=str(status or ''), note=str(note or ''))
                if any(value and value.tzinfo is not None for value in (punch.check_in, punch.check_out, punch.lunch_out, punch.lunch_in)):
                    raise ValueError()
                if punch.lunch_out and punch.lunch_in and punch.lunch_out >= punch.lunch_in:
                    raise ValueError()
                if punch.lunch_in and not time(12) <= punch.lunch_in < time(18):
                    raise ValueError()
            except (ValueError, TypeError):
                raise HTTPException(422, f'第 {line} 行的员工编号、日期或时间格式不正确，或同一员工同一天记录重复') from None
            try:
                hours = attendance_hours(punch, *(fields.get(key) for key in HOUR_HEADERS))
            except InvalidOvertime:
                raise HTTPException(422, f'第 {line} 行{OVERTIME_RULE}') from None
            except ValueError:
                raise HTTPException(422, f'第 {line} 行时长、加班或缺勤须为 0 到 24 的小时数，最多两位小数') from None
            data = punch.model_dump(mode='json')
            for field in ('lunch_out','lunch_in'):
                if data[field] is None:
                    del data[field]
            records[key] = {**data, **hours}
        if not records:
            raise HTTPException(422, '文件没有可导入的考勤记录')
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, '无法读取文件，请检查是否为有效的 CSV 或 XLSX') from None
    return records


@router.get('/attendance/template')
def attendance_template():
    return Response('\ufeff' + ','.join(ATTENDANCE_HEADERS) + '\r\n', media_type='text/csv',
                    headers={'Content-Disposition': 'attachment; filename="attendance-template.csv"'})


@router.get('/attendance/employees')
@router.get('/payslips/employees')
def monthly_employees():
    with Session() as db:
        return employee_choices(db)


@router.get('/contributions/employees')
def contribution_employees():
    with Session() as db:
        return employee_choices(db, include_legacy_number=True)


@router.post('/attendance/import')
async def import_attendance(request: Request, month: Month, form: Literal['csv', 'xlsx']):
    data = await upload_bytes(request, 4 * 1024 * 1024)
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(save_attendance, data, form, month)


def save_attendance(data, form, month, *, create_company=None):
    records = parse_attendance(data, form, month)
    ids = {key[0] for key in records}
    with Session.begin() as db:
        query = employees_query().where(Employee.id.in_(ids))
        if create_company is not None:
            query = query.where(Employee.company_id == create_company)
        allowed = set(db.scalars(query.with_only_columns(Employee.id)
                                 .order_by(Employee.id).with_for_update(of=Employee)))
        if ids != allowed:
            raise HTTPException(422, '文件含不存在或无权管理的员工编号')
        for (employee_id, work_date), payload in sorted(records.items()):
            stmt = insert(Attendance).values(employee_id=employee_id, work_date=work_date, encrypted=encode(payload))
            if create_company is not None:
                if not db.execute(stmt.on_conflict_do_nothing().returning(Attendance.employee_id)).scalar_one_or_none():
                    raise HTTPException(409, '考勤已存在，整批未写入')
                continue
            db.execute(stmt.on_conflict_do_update(index_elements=['employee_id', 'work_date'],
                                                  set_={'encrypted': stmt.excluded.encrypted}))
        audit(db, 'enterprise_attendance_import', month, {'records': len(records), 'employees': len(ids)})
    return {'count': len(records)}


def flexible_shift(check_in, check_out, lunch_in=None):
    if not check_in:
        return None, '缺卡' if check_out else '—'
    start = time.fromisoformat(check_in)
    if not time(8) <= start <= time(10):
        return None, '上班时间待核对'
    shift = timedelta(hours=10, seconds=-lunch_credit_seconds(lunch_in))
    end = (datetime.combine(date.min, start) + shift).time()
    if not check_out:
        return end.isoformat(), '缺卡'
    return end.isoformat(), '早退' if time.fromisoformat(check_out) < end else '正常'


def attendance_rows(db, month, employee):
    if employee is None:
        return []
    return monthly_attendance(db, month, employee.id)


def monthly_attendance(db, month, employee_id=None):
    first = date.fromisoformat(month + '-01')
    last = first.replace(day=monthrange(first.year, first.month)[1])
    query = select(Attendance).where(Attendance.work_date.between(first, last))
    if employee_id is None:
        query = query.join(Employee).join(Company).where(company_scope()).order_by(Company.id, Employee.id)
    else:
        query = query.where(Attendance.employee_id == employee_id)
    records = db.scalars(query.order_by(Attendance.work_date))
    rows = []
    for row in records:
        data = decode(row)
        if 'hours' not in data:
            data.update(attendance_hours(Punch(**data)))
        # Apply the rule to legacy daily values before summing without rewriting punches.
        data['overtime_hours'] = money(payable_overtime(Decimal(data['overtime_hours'])))
        expected, result = flexible_shift(data.get('check_in'), data.get('check_out'), data.get('lunch_in'))
        if employee_id is None:
            data['employee_id'] = row.employee_id
        rows.append({'date': row.work_date, 'expected_out': expected, 'shift_result': result, **data})
    return rows


@router.get('/attendance')
def list_attendance(month: Month, employee_id: int | None = None):
    with Session() as db:
        if employee_id is None:
            return monthly_attendance(db, month)
        return attendance_rows(db, month, get_employee(db, employee_id))


@router.get('/self')
def self_records(month: Month):
    with Session() as db:
        employee = own_employee(db)
        available = employee is not None and db.scalar(
            select(Payslip.employee_id).where(Payslip.employee_id == employee.id, Payslip.month == month)
        ) is not None
        return {'linked': employee is not None, 'rows': attendance_rows(db, month, employee), 'payslip': available}


@router.get('/payslips')
def list_payslips(month: Month):
    with Session() as db:
        return list(db.scalars(select(Payslip.employee_id).join(Employee).join(Company)
                               .where(Payslip.month == month, company_scope())))


@router.post('/payslips')
async def upload_payslip(request: Request, month: Month, employee_id: int):
    data = await upload_bytes(request, 5 * 1024 * 1024)
    if not data.startswith(b'%PDF-') or b'%%EOF' not in data[-1024:]:
        raise HTTPException(422, '请上传有效的 PDF 工资条')
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(save_payslip, employee_id, month, data)


def save_payslip(employee_id, month, data):
    with Session.begin() as db:
        get_employee(db, employee_id, lock=True)
        record = db.get(Payslip, (employee_id, month)) or Payslip(employee_id=employee_id, month=month)
        if record.encrypted_details:
            raise HTTPException(409, '已生成的工资条请通过工资计算更新')
        record.encrypted = cipher().encrypt(data)
        db.add(record)
        audit(db, 'enterprise_payslip_save', employee_id, {'month': month})
    return {'ok': True}


def payslip_download(db, employee, month):
    record = db.get(Payslip, (employee.id, month)) if employee else None
    if record is None:
        raise HTTPException(404, '该月工资条尚未发布')
    audit(db, 'enterprise_payslip_download', employee.id, {'month': month})
    return Response(cipher().decrypt(record.encrypted), media_type='application/pdf',
                    headers={'Content-Disposition': f'attachment; filename="payslip-{month}.pdf"'})


@router.get('/self/payslip')
def download_own_payslip(month: Month):
    with Session.begin() as db:
        return payslip_download(db, own_employee(db), month)


@router.get('/payslips/download')
def download_managed_payslip(month: Month, employee_id: int):
    with Session.begin() as db:
        return payslip_download(db, get_employee(db, employee_id), month)


def calculate(body):
    def amount(base, rate):
        if base is None or rate is None:
            return None
        return str((base * rate / 100).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))

    totals = {
        'housing_employee': amount(body.housing_base, body.housing_employee_rate),
        'housing_company': amount(body.housing_base, body.housing_company_rate),
    }
    if body.insurance_rates is None and (body.social_employee_rate is not None or body.social_company_rate is not None):
        return {**totals, 'social_employee': amount(body.social_base, body.social_employee_rate),
                'social_company': amount(body.social_base, body.social_company_rate)}
    rates = insurance_defaults(body.social_tier)
    if body.insurance_rates:
        rates = rates.model_copy(update=body.insurance_rates.model_dump(exclude_unset=True))
    details = {}
    for key, rate in rates.model_dump().items():
        base = body.social_base
        if key.startswith(('medical_', 'maternity_')) and body.medical_base is not None:
            base = body.medical_base
        elif key.startswith('unemployment_') and body.unemployment_base is not None:
            base = body.unemployment_base
        details[key] = amount(base, rate)
    for side in ('employee', 'company'):
        parts = [v for key, v in details.items() if key.endswith('_' + side)]
        totals['social_' + side] = None if None in parts else money(sum(Decimal(v) for v in parts))
    return {**totals, 'insurance_rates': rates.model_dump(mode='json'), 'insurance_amounts': details,
            'social_employee_rate': None, 'social_company_rate': None}


@router.get('/contributions')
def list_contributions(month: Month):
    with Session() as db:
        return [dict(employee_id=row.employee_id, **decode(row)) for row in db.scalars(
            select(Contribution).join(Employee).join(Company).where(Contribution.month == month, company_scope())
            .order_by(Contribution.employee_id)
        )]


@router.post('/contributions')
def save_contribution(body: ContributionBody):
    return write_contribution(body)


def write_contribution(body, *, create_company=None):
    result = {**body.model_dump(mode='json', exclude={'employee_id'}), **calculate(body)}
    with Session.begin() as db:
        employee = get_employee(db, body.employee_id, lock=True)
        if create_company is not None and employee.company_id != create_company:
            raise HTTPException(404, '员工不存在或无权访问')
        record = db.get(Contribution, (body.employee_id, body.month))
        if create_company is not None and record:
            raise HTTPException(409, '该员工当月缴纳记录已存在')
        record = record or Contribution(
            employee_id=body.employee_id, month=body.month)
        record.encrypted = encode(result)
        db.add(record)
        audit(db, 'enterprise_contribution_save', body.employee_id, {'month': body.month})
    return result


class PayrollInputs(Body):
    expected_hours: Decimal = Field(gt=0, le=744, decimal_places=2)
    overtime_rate: Money
    overtime_hours_override: Decimal | None = Field(default=None, ge=0, le=744, decimal_places=2)
    overtime_pay_override: Money | None = None
    absence_override: Money | None = None
    attendance_bonus: Money = Decimal(200)
    other_deduction: Money = Decimal(0)
    peak: Money = Decimal(0)
    heat: Money = Decimal(0)
    holiday: Money = Decimal(0)
    other: Money = Decimal(0)
    allowance: Money = Field(default=Decimal(5000), le=60000)
    deductions: Money = Decimal(0)
    exempt: Money = Decimal(0)
    relief: Money = Decimal(0)
    prior_base: Decimal | None = Field(default=None, max_digits=15, decimal_places=2)
    prior_paid: Money | None = None
    prior_relief: Money = Decimal(0)
    confirm_missing: bool = False


    @field_validator('overtime_hours_override')
    @classmethod
    def check_overtime(cls, value):
        if value is not None and value != payable_overtime(value):
            raise ValueError(OVERTIME_RULE)
        return value


def saved_payroll_inputs(values):
    # Legacy manual adjustments can predate half-hour validation.
    key = 'overtime_hours_override'
    if values.get(key) is not None:
        return {**values, key: money(payable_overtime(Decimal(values[key])))}
    return values


# Statutory dates under the 2025 holiday rules. Lunar dates and Qingming
# from https://www.hko.gov.hk/tc/gts/time/calendar/pdf/files/YYYY.pdf
# New Year's Day (lunar), Qingming, Dragon Boat, Mid-Autumn
FESTIVALS = {
    2025: ('01-29', '04-04', '05-31', '10-06'),
    2026: ('02-17', '04-05', '06-19', '09-25'),
    2027: ('02-06', '04-05', '06-09', '09-15'),
    2028: ('01-26', '04-04', '05-28', '10-03'),
    2029: ('02-13', '04-04', '06-16', '09-22'),
    2030: ('02-03', '04-05', '06-05', '09-12'),
}


def scheduled_hours(month):
    year, number = map(int, month.split('-'))
    if year not in FESTIVALS:
        return None
    spring, *other = FESTIVALS[year]
    first = date.fromisoformat(f'{year}-{spring}')
    holidays = {first + timedelta(days=i) for i in range(-1, 3)}
    holidays.update(date.fromisoformat(f'{year}-{md}') for md in
                    ('01-01', '05-01', '05-02', '10-01', '10-02', '10-03', *other))
    days = (date(year, number, i) for i in range(1, monthrange(year, number)[1]+1))
    return 8 * sum(day.weekday() != 6 and day not in holidays for day in days)


def payroll_source(db, employee, month):
    profile = decode(employee)
    rows = attendance_rows(db, month, employee)
    contribution = db.get(Contribution, (employee.id, month))
    amounts = decode(contribution) if contribution else {}
    existing = db.get(Payslip, (employee.id, month))
    year_start = month[:4] + '-01'
    prior = {'base':'0', 'paid':'0', 'relief':'0'}
    if month != year_start:
        previous = db.get(Payslip, (employee.id, month[:5] + f'{int(month[5:])-1:02}'))
        prior = payroll_details(previous)['cumulative'] if previous and previous.encrypted_details else None
    missing = []
    if not rows:
        missing.append('考勤')
    if amounts.get('social_employee') is None:
        missing.append('个人社保')
    if amounts.get('housing_employee') is None:
        missing.append('个人公积金')
    details = amounts.get('insurance_amounts') or {}
    actual = sum((Decimal(r['hours']) for r in rows), Decimal(0))
    late_count = sum(1 for r in rows if '迟到' in r['status'] or
                     (r.get('check_in') and time.fromisoformat(r['check_in']) > time(10)))
    return dict(employee_id=employee.id, month=month, employee=profile['name'],
                department=profile.get('department',''), company_id=employee.company_id,
                actual_hours=money(actual), late_count=late_count,
                pension=details.get('pension_employee'), medical=details.get('medical_employee'),
                unemployment=details.get('unemployment_employee'),
                company=db.get(Company, employee.company_id).name, salary=profile.get('basic_salary'),
                social_company=amounts.get('social_company'),
                insurance_breakdown=[
                    dict(label=label, employee=details.get(key+'_employee'), company=details.get(key+'_company'))
                    for key,label in [('pension','基本养老保险'), ('medical','基本医疗保险'),
                                      ('unemployment','失业保险'), ('maternity','生育保险'), ('injury','工伤保险')]
                ] if any(v is not None for v in details.values()) else [],
                social=amounts.get('social_employee') or '0', housing=amounts.get('housing_employee') or '0',
                overtime_hours=money(sum(Decimal(r['overtime_hours']) for r in rows)),
                absence_hours=money(sum(Decimal(r['absence_hours']) for r in rows)),
                days=len(rows), missing=missing, prior=prior,
                version=hashlib.sha256(existing.encrypted).hexdigest() if existing else '')


def payroll_details(record):
    return json.loads(cipher().decrypt(record.encrypted_details.encode()))


@router.get('/payslips/source')
def payslip_source(month: Month, employee_id: int):
    with Session() as db:
        employee = get_employee(db, employee_id)
        source = payroll_source(db, employee, month)
        source['scheduled_hours'] = scheduled_hours(month)
        existing = db.get(Payslip, (employee.id, month))
        draft = db.get(Draft, (employee.id, month))
        if draft:
            source['inputs'] = saved_payroll_inputs(decode(draft))
        elif existing and existing.encrypted_details:
            source['inputs'] = saved_payroll_inputs(payroll_details(existing)['inputs'])
        return source


def monthly_statement(source, body):
    if source['salary'] is None:
        raise HTTPException(422, '请先补录基本薪资')
    if source['missing'] and not body.confirm_missing:
        raise HTTPException(422, '请补齐缺失的月度记录或确认按零计算')
    if source['prior'] is None:
        if body.prior_base is None or body.prior_paid is None:
            raise HTTPException(422, '请填本年度截至上月的累计计税余额和已扣税额，无则填 0')
        source['prior'] = dict(base=money(body.prior_base), paid=money(body.prior_paid), relief=money(body.prior_relief))
    if Decimal(source['absence_hours']) > body.expected_hours:
        raise HTTPException(422, '缺勤时长超过应出勤时长，请核对考勤')
    return compute_payroll(source, body)


def payroll_row(source, status, statement=None):
    keys = ('employee_id','employee','company_id','company','department','month','salary','pension',
            'medical','unemployment','social','housing','days','actual_hours','late_count','absence_hours','overtime_hours','missing')
    row = {key:source.get(key) for key in keys}
    row['status'] = status
    if not statement:
        for field, label in [('housing','个人公积金'), ('social','个人社保')]:
            if label in source['missing']:
                row[field] = None
        if source['days']:
            if source['late_count'] > 3:
                row['full'] = False
                row['bonus'] = '0.00'
            for key in ('absence','overtime'):
                if not Decimal(source[key+'_hours']):
                    row[key] = '0.00'
        return row
    row['overtime_hours'] = statement['overtime_hours']
    for key in ('heat','peak','holiday','other','other_deduction'):
        row[key] = statement['inputs'].get(key, '0.00')
    for key in ('bonus','full','gross','absence','overtime','net','tax'):
        row[key] = statement.get(key)
    # Older published PDFs only stored the gross, overtime and absence in their lines.
    lines = {line['label']:line['amount'] for line in statement['lines']}
    for key, label in [('gross','应发工资'),('absence','缺勤扣款'),('overtime','加班工资')]:
        if row[key] is None and label in lines:
            row[key] = money(abs(Decimal(lines[label]))) if key == 'absence' else lines[label]
    return row


@router.get('/payslips/summary')
def payroll_summary(month: Month):
    results = []
    with Session() as db:
        for employee in db.scalars(employees_query().order_by(Employee.company_id, Employee.id)):
            key = (employee.id, month)
            draft = db.get(Draft, key)
            slip = db.get(Payslip, key)
            if slip and not draft and slip.encrypted_details:
                saved = payroll_details(slip)
                saved.setdefault('company_id', employee.company_id)
                saved.setdefault('department', decode(employee).get('department',''))
                results.append({**payroll_row(saved, '已发布', saved),
                                'revision': hashlib.sha256(slip.encrypted).hexdigest()})
                continue
            hired = decode(employee).get('hired_on')
            if hired and hired[:7] > month and not (draft or slip):
                continue
            source = payroll_source(db, employee, month)
            if not draft:
                results.append(payroll_row(source, '历史工资条' if slip else '待计算'))
                continue
            try:
                statement = monthly_statement(source, PayrollInputs(**saved_payroll_inputs(decode(draft))))
            except HTTPException as exc:
                if exc.status_code != 422:
                    raise
                results.append({**payroll_row(source, '待核对'), 'warning':exc.detail})
            else:
                results.append(payroll_row(source, '草稿', statement))
    return results


def check_later_payslips(db, employee_id, month):
    later = db.scalar(select(Payslip.month).where(
        Payslip.employee_id == employee_id, Payslip.month > month,
        Payslip.month <= month[:4]+'-12', Payslip.encrypted_details.is_not(None)
    ).order_by(Payslip.month.desc()))
    if later:
        raise HTTPException(409, f'{later} 已发布。请在薪酬页从该月起倒序撤回后续工资条，核对后按月份顺序发布。')


def withdraw_to_draft(db, employee_id, month, revision):
    key = (employee_id, month)
    slip = db.get(Payslip, key, with_for_update=True)
    if not slip or not slip.encrypted_details or hashlib.sha256(slip.encrypted).hexdigest() != revision:
        raise HTTPException(409, '工资条已变化或缺少核算明细，请刷新后核对')
    check_later_payslips(db, employee_id, month)
    if db.get(Draft, key):
        raise HTTPException(409, '已有草稿，无法覆盖')
    inputs = saved_payroll_inputs(payroll_details(slip)['inputs'])
    db.add(Draft(employee_id=employee_id, month=month, encrypted=encode(inputs)))
    db.delete(slip)
    audit(db, 'enterprise_payslip_withdraw', employee_id, {'month':month, 'revision':revision})


@router.post('/payslips/withdraw')
def withdraw_payslip(month: Month, employee_id: int, revision: str):
    with Session.begin() as db:
        employee = get_employee(db, employee_id, lock=True)
        withdraw_to_draft(db, employee.id, month, revision)
    return {'ok':True}


@router.post('/payslips/calculate')
def payroll(body: PayrollInputs, month: Month, employee_id: int, revision: str | None = None, save_draft: bool = False):
    with Session.begin() as db:
        employee = get_employee(db, employee_id, lock=True)
        source = payroll_source(db, employee, month)
        statement = monthly_statement(source, body)
        digest = hashlib.sha256(json.dumps(statement, sort_keys=True).encode()).hexdigest()
        if revision is None:
            return {**statement, 'revision':digest}
        if revision != digest:
            raise HTTPException(409, '数据已变化，请重新计算并核对工资条')
        draft = db.get(Draft, (employee.id, month))
        if save_draft:
            if source['version']:
                raise HTTPException(409, '该月已发布，请核对后重新发布')
            draft = draft or Draft(employee_id=employee.id, month=month)
            draft.encrypted = encode(statement['inputs'])
            db.add(draft)
            audit(db, 'enterprise_payroll_draft', employee.id, {'month':month})
            return {'ok':True}
        check_later_payslips(db, employee.id, month)
        if draft:
            db.delete(draft)
        record = db.get(Payslip, (employee.id, month)) or Payslip(employee_id=employee.id, month=month)
        record.encrypted = cipher().encrypt(render_pdf(statement))
        record.encrypted_details = encode(statement)
        db.add(record)
        audit(db, 'enterprise_payslip_generate', employee.id, {'month':month})
        return {'ok':True}
