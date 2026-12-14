import json
from datetime import date
from sqlalchemy import select
from app.access_models import Role, PersonalToken
from app.db import Session
from app.models import User, AccessAudit, now
from app.integration_enterprise import TOOLS, PREFIX, GRANT
from app.enterprise_people import Employee, Attendance, Contribution, Company, decode, encode
from app.mcp_features import ACTION
from app.permissions import normalize
from test_rbac_tokens import setup, real_auth
from test_mcp_products import rpc, call

COMPANY, EMPLOYEE, ATTENDANCE, CONTRIBUTION = [t[0] for t in TOOLS]
PERMS = [GRANT+'.operate']+[t[2]+'.operate' for t in TOOLS]
PROFILE = dict(name='private-name', gender='女', phone='private-phone', basic_salary='8888.00')


def visible(c):
    return {t['name'] for t in rpc(c,'tools/list')['result']['tools'] if t['name'].startswith('enterprise_')}


def denied(c,name,body):
    result = rpc(c,'tools/call',dict(name=name,arguments={'body':body}))
    assert 'error' in result or result['result']['isError'], result


def seed():
    c,(uid,rid,tid,_),_=setup(PERMS)
    with Session.begin() as db:
        a,b = [Company(name=x,store='DemoStoreA') for x in ('A','B')]
        db.add_all([a,b])
        db.flush()
        db.get(User,uid).company_ids=[a.id]
        other=Employee(company_id=b.id,encrypted=encode(PROFILE))
        db.add(other)
        db.flush()
        return c,uid,rid,tid,a.id,b.id,other.id


def test_enterprise_permissions_are_live_and_separate():
    c,uid,rid,tid,a,b,_=seed()
    data = dict(PROFILE,company_id=a)
    assert visible(c)=={EMPLOYEE, ATTENDANCE, CONTRIBUTION}
    caps=c.get('/api/integration/capabilities').json()['tools']
    assert {t['name'] for t in caps if t['name'].startswith('enterprise_')}==visible(c)
    denied(c,COMPANY,dict(store='DemoStoreA',name='new'))
    denied(c,EMPLOYEE,dict(data,company_id=b))
    denied(c,EMPLOYEE,dict(data,employee_id=1))
    for _,_,_,_,_,path,_ in TOOLS:
        assert c.post(path,json=data).status_code==403
    for path in ('/api/enterprise-people/employees','/api/enterprise-people/payslips/calculate',
                 '/api/enterprise-ledger/settings/companies','/api/enterprise-people/contributions'):
        assert c.post(path,json=data).status_code==403
    for perms in [[],PERMS[1:],[GRANT+'.operate','enterprise-ledger.employees.view'],
                  [GRANT+'.operate','enterprise-ledger.operate','enterprise-ledger.payslips.operate']]:
        with Session.begin() as db:
            db.get(Role,rid).permissions=normalize(perms)
        assert not visible(c)
        denied(c,EMPLOYEE,data)
    with Session.begin() as db:
        db.get(Role,rid).permissions=normalize([GRANT+'.operate','enterprise-ledger.employees.operate'])
        db.get(User,uid).company_ids=[]
    assert not visible(c)
    denied(c,EMPLOYEE,data)
    with Session.begin() as db:
        db.get(User,uid).company_ids=[a]
    assert visible(c)=={EMPLOYEE}
    with Session.begin() as db:
        db.add(AccessAudit(actor='test',action=ACTION,target='global',detail={'overrides':{EMPLOYEE:False}}))
    assert not visible(c)
    denied(c,EMPLOYEE,data)
    with Session.begin() as db:
        assert not db.scalar(select(Employee).where(Employee.company_id==a))
        db.get(PersonalToken,tid).revoked_at=now()
    assert c.post('/mcp',json={}).status_code==401


def test_enterprise_create_only_company_scope_and_audit():
    c,uid,rid,tid,a,b,other=seed()
    created=call(c,EMPLOYEE,{'body':dict(PROFILE,company_id=a)})
    assert list(created)==['id']
    eid=created['id']
    day=dict(employee_id=eid,work_date='2026-11-02',check_in='10:00',check_out='20:00')
    batch=dict(company_id=a,month='2026-11',records=[day])
    denied(c,ATTENDANCE,dict(batch,records=[day,dict(day,employee_id=other)]))
    denied(c,ATTENDANCE,dict(batch,company_id=b))
    assert call(c,ATTENDANCE,{'body':batch})=={'count':1}
    denied(c,ATTENDANCE,dict(batch,records=[dict(day,work_date='2026-11-01'),dict(day,check_out='19:00')]))
    record=dict(company_id=a,employee_id=eid,month='2026-11',social_tier='深户一档',
                housing_base=5000,housing_employee_rate=8,insurance_rates={'pension_employee':8})
    denied(c,CONTRIBUTION,dict(record,employee_id=other))
    denied(c,CONTRIBUTION,dict(record,company_id=b))
    assert call(c,CONTRIBUTION,{'body':record})=={'count':1}
    denied(c,CONTRIBUTION,dict(record,housing_base=100))
    with Session.begin() as db:
        assert not db.get(Attendance,(eid,date(2026,11,1)))
        assert decode(db.get(Attendance,(eid,date(2026,11,2))))['hours']=='8.00'
        assert decode(db.get(Contribution,(eid,'2026-11')))['housing_employee']=='400.00'
        log=json.dumps([x.detail for x in db.scalars(select(AccessAudit))])
        assert 'private-phone' not in log and 'private-name' not in log
        db.get(User,uid).is_admin=1
    assert visible(c)=={COMPANY,EMPLOYEE,ATTENDANCE,CONTRIBUTION}
    company=dict(name='C',store='DemoStoreA',established_on='2026-01-01')
    assert call(c,COMPANY,{'body':company})['id']
    denied(c,COMPANY,company)
    assert c.post(PREFIX+'company',json=company).status_code==403


def test_disabled_and_expired_and_scoped_calls():
    from datetime import timedelta
    c,uid,rid,tid,a,b,other=seed()
    with Session.begin() as db:
        db.get(User,uid).company_ids=[a,b]
    denied(c,CONTRIBUTION,dict(employee_id=other,company_id=a,month='2026-11'))
    denied(c,ATTENDANCE,dict(company_id=a,month='2026-11',records=[
        dict(employee_id=other,work_date='2026-11-01',hours=8)]))
    with Session.begin() as db:
        db.get(User,uid).active=0
    assert c.post('/mcp',json={}).status_code==401
    with Session.begin() as db:
        db.get(User,uid).active=1
        db.get(PersonalToken,tid).expires_at=now()-timedelta(seconds=1)
    assert c.post('/mcp',json={}).status_code==401
