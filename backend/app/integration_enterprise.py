"""Create-only enterprise MCP tools. Web edit/import routes stay closed to tokens."""
import csv
from contextvars import ContextVar
from datetime import date
from io import StringIO
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from .auth import principal
from .permissions import can
from .enterprise_ledger import CompanyBody, save_company
from .enterprise_people import (ATTENDANCE_HEADERS, Body, ContributionBody, Month, Money,
                                Profile, save_attendance, write_contribution, save_employee)

PREFIX = '/api/integration/enterprise/'
GRANT = 'enterprise-ledger.mcp'
# Only the in-process MCP dispatcher sets this value, never an HTTP header.
dispatch_path = ContextVar('enterprise_mcp_path', default=None)


def allowed(user, key):
    if not user or not user.get('token_id'):
        return False
    if user.get('is_admin'):
        return True
    return (key != 'enterprise-ledger.company' and bool(user.get('company_ids'))
            and can(user, GRANT, 'operate') and can(user, key, 'operate'))


def guard(request: Request):
    path = request.url.path
    if (dispatch_path.get() != path or request.query_params
            or not allowed(principal.get(), KEYS[path])):
        raise HTTPException(403, '没有此企业新增权限')


router = APIRouter(prefix=PREFIX.rstrip('/'), dependencies=[Depends(guard)])
Clock = Annotated[str, Field(pattern=r'^(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d)?$')]


class AttendanceDay(Body):
    employee_id: int = Field(gt=0)
    work_date: date
    check_in: Clock | None = None
    check_out: Clock | None = None
    lunch_out: Clock | None = None
    lunch_in: Clock | None = None
    hours: Money | None = None
    overtime_hours: Money | None = None
    absence_hours: Money | None = None
    status: str = Field(default='', max_length=40)
    note: str = Field(default='', max_length=200)


class AttendanceBatch(Body):
    company_id: int = Field(gt=0)
    month: Month
    records: list[AttendanceDay] = Field(min_length=1, max_length=1000)


class ContributionCreate(ContributionBody):
    company_id: int = Field(gt=0)


@router.post('/company')
def company_create(body: CompanyBody):
    return save_company(body)


@router.post('/employees')
def employee_create(body: Profile):
    return save_employee(body)


@router.post('/attendance')
def attendance_create(body: AttendanceBatch):
    stream = StringIO()
    writer = csv.writer(stream)
    writer.writerow(ATTENDANCE_HEADERS)
    for row in body.records:
        if row.hours is None and not (row.check_in and row.check_out):
            raise HTTPException(422, '缺卡请明确填写时长，全天缺勤填 0')
        writer.writerow([row.employee_id, row.work_date, row.check_in, row.check_out,
                         row.hours, row.overtime_hours, row.absence_hours, row.status,
                         row.note, row.lunch_out, row.lunch_in])
    return save_attendance(stream.getvalue().encode(), 'csv', body.month, create_company=body.company_id)


@router.post('/contributions')
def contribution_create(body: ContributionCreate):
    data = ContributionBody.model_validate(body.model_dump(exclude={'company_id'}, exclude_unset=True))
    write_contribution(data, create_company=body.company_id)
    return {'count': 1}


def schema(model):
    root = model.model_json_schema()
    definitions = root.pop('$defs', {})

    def expand(value):
        if isinstance(value, dict):
            if '$ref' in value:
                return expand(definitions[value['$ref'].split('/')[-1]])
            return {k: expand(v) for k, v in value.items()}
        if isinstance(value, list):
            return [expand(v) for v in value]
        return value

    return {'type':'object', 'properties':{'body':expand(root)}, 'required':['body'],
            'additionalProperties':False}


TOOLS = [
    ('enterprise_'+name+'_create', description, 'enterprise-ledger.'+tab, 'operate',
     'POST', PREFIX+tab, schema(model))
    for name, tab, model, description in [
        ('company','company',CompanyBody,'新增企业信息，仅管理员可操作，store 填已配置店铺。'),
        ('employee','employees',Profile,'新增员工，仅限已授权企业，company_id 为企业编号，user_id 为可选绑定账号编号。'),
        ('attendance','attendance',AttendanceBatch,'新增考勤，单企业单月批量录入，employee_id 为员工编号，时间用 HH:mm，已有记录整批拒绝。'),
        ('contribution','contributions',ContributionCreate,'新增社保公积金缴纳记录，按企业、员工和月份核对，比例用百分数，已有记录不覆盖。'),
    ]
]
KEYS = {tool[5]: tool[2] for tool in TOOLS}
