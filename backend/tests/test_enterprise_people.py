from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import Workbook
from pypdf import PdfWriter
from sqlalchemy import select

from app import auth
from app.db import Session
from app.enterprise_people_models import EnterpriseEmployee
from app.main import app
from app.models import AccessAudit, User

client = TestClient(app, headers={'X-ERP-Client': 'web'})
base = '/api/enterprise-people'
month = '2026-11'


def create_staff():
    with Session.begin() as db:
        users = [
            User(username='sample-a', stores=['DemoStoreA'], default_store='DemoStoreA', password_hash='fixture'),
            User(username='sample-b', stores=['DemoStoreB'], default_store='DemoStoreB', password_hash='fixture'),
        ]
        db.add_all(users)
        db.flush()
    staff = []
    for username, store, user in zip(('Example A', 'Example B'), ('DemoStoreA', 'DemoStoreB'), users):
        c = client.post('/api/enterprise-ledger/settings/companies', json={'name': username, 'store': store})
        assert c.status_code == 200
        profile = {'company_id': c.json()['id'], 'user_id': user.id, 'name': username, 'gender': '女',
                   'hired_on':'2026-02-01', 'id_number': 'EXAMPLE-ID', 'basic_salary': '5000.00'}
        r = client.post(base+'/employees', json=profile)
        assert r.status_code == 200, r.text
        staff.append((r.json()['id'], user.id))
    return staff


def employee_company(employee_id):
    with Session() as db:
        return db.get(EnterpriseEmployee, employee_id).company_id


def set_actor(monkeypatch, user_id, permissions, stores=()):
    current = {'id': user_id, 'username': 'sample-member', 'is_admin': False,
               'stores': list(stores), 'permissions': permissions}
    monkeypatch.setattr(auth, 'resolve_session', lambda _: current)
    return current


def test_encrypted_profiles_company_scope_and_admin_only_permission_grants(monkeypatch):
    (first, user), (second, _) = create_staff()
    with Session() as db:
        data = db.get(EnterpriseEmployee, first).encrypted
        assert 'EXAMPLE-ID' not in data and 'basic_salary' not in data
        assert not any('EXAMPLE-ID' in str(a.detail) for a in db.scalars(select(AccessAudit)))
    current = set_actor(monkeypatch, user, [])
    assert client.get(base+'/employees').status_code == 403
    current['permissions'] = ['enterprise-ledger.employees.view']
    current['stores'] = ['DemoStoreA', 'DemoStoreB']
    current['company_ids'] = [employee_company(first)]
    assert [row['id'] for row in client.get(base+'/employees').json()] == [first]
    assert client.get(base+'/employees').json()[0]['hired_on'] == '2026-02-01'
    assert 'id_number' not in client.get(base+'/employees').json()[0]
    assert client.get(base+f'/employees/{first}').json()['id_number'] == 'EXAMPLE-ID'
    assert client.get(base+f'/employees/{second}').status_code == 404
    assert client.get('/api/enterprise-ledger/overview').status_code == 403
    current['permissions'] += ['users.view','users.roles.view','users.roles.operate']
    role = client.post('/api/access/roles', json={'name':'Unauthorized role','permissions':['enterprise-ledger.self.view']})
    assert role.status_code == 403


def test_attendance_import_and_employee_only_payslips(monkeypatch):
    (first, user), (second, other_user) = create_staff()
    csv = ('员工编号,日期,上班时间,下班时间,状态,备注\n'
           f'{first},{month}-01,08:30,18:00,正常,\n'
           f'{second},{month}-02,09:00,18:00,正常,').encode()
    url = base+f'/attendance/import?month={month}&form=csv'
    assert client.post(url, content=csv).json() == {'count':2}
    workbook = Workbook()
    workbook.active.append(['员工编号','日期','上班时间','下班时间','状态','备注'])
    workbook.active.append([first, f'{month}-01', '08:45', '18:00', '正常', '补卡'])
    xlsx = BytesIO()
    workbook.save(xlsx)
    assert client.post(url.replace('form=csv','form=xlsx'), content=xlsx.getvalue()).json() == {'count':1}
    writer = PdfWriter()
    writer.add_blank_page(width=150, height=150)
    pdf = BytesIO()
    writer.write(pdf)
    assert client.post(base+f'/payslips?month={month}&employee_id={first}', content=pdf.getvalue()).status_code == 200

    current = set_actor(monkeypatch, user, ['enterprise-ledger.self.view'])
    own = client.get(base+'/self', params={'month':month,'employee_id':second})
    assert own.json()['rows'] == [
        {'date':month+'-01','check_in':'08:45:00','check_out':'18:00:00','status':'正常','note':'补卡',
         'hours':'7.25','overtime_hours':'0.00','absence_hours':'0.75',
         'expected_out':'18:45:00','shift_result':'早退'},
    ]
    assert own.json()['payslip']
    response = client.get(base+'/self/payslip', params={'month':month})
    assert response.content == pdf.getvalue()
    assert response.headers['content-disposition'].startswith('attachment')
    assert client.get(base+'/payslips/download', params={'month':month,'employee_id':first}).status_code == 403
    assert client.post(url, content=csv).status_code == 403
    current['id'] = other_user
    assert client.get(base+'/self/payslip', params={'month':month}).status_code == 404

    current['permissions'] = ['enterprise-ledger.attendance.view','enterprise-ledger.attendance.operate']
    current['stores'] = ['DemoStoreA', 'DemoStoreB']
    current['company_ids'] = [employee_company(first)]
    assert client.get(base+'/attendance/template').status_code == 200
    assert client.post(url.replace('form=csv','form=xlsx'), content=xlsx.getvalue()).json() == {'count':1}
    assert client.post(url, content=csv).status_code == 422
    assert client.get(base+'/attendance', params={'month':month,'employee_id':first}).json()[0]['check_in'] == '08:45:00'

    scoped_csv = b'\n'.join(csv.splitlines()[:2])
    assert client.post(url, content=scoped_csv).json() == {'count':1}
    assert client.get(base+'/attendance', params={'month':month,'employee_id':first}).json()[0]['check_in'] == '08:30:00'
    current['permissions'] = ['enterprise-ledger.attendance.view']
    assert client.post(url, content=scoped_csv).status_code == 403


def test_contributions_record_actual_paid_date_and_remain_separate(monkeypatch):
    (first, user), _ = create_staff()
    payload = {'employee_id':first,'month':month,'social_base':'6000.13','housing_base':'5400',
               'social_employee_rate':'10.3','social_company_rate':'20',
               'housing_employee_rate':'5','housing_company_rate':'7','paid_on':month+'-20'}
    result = client.post(base+'/contributions', json=payload)
    assert result.status_code == 200, result.text
    for tier in ('深户一档','非深户一档','非深户二档'):
        assert client.post(base+'/contributions', json=dict(payload,social_tier=tier,computer_number='00123')).status_code == 200
        assert client.get(base+'/contributions', params={'month':month}).json()[0]['social_tier'] == tier
    assert client.get(base+'/contributions', params={'month':month}).json()[0]['computer_number'] == '00123'
    assert client.post(base+'/contributions', json=dict(payload,social_tier='其他')).status_code == 422
    assert result.json()['social_employee'] == '618.01'
    assert result.json()['housing_company'] == '378.00'
    current = set_actor(monkeypatch, user, ['enterprise-ledger.attendance.view'], ['DemoStoreA'])
    assert client.get(base+'/contributions', params={'month':month}).status_code == 403
    current['permissions'] = ['enterprise-ledger.contributions.view']
    assert client.get(base+'/contributions', params={'month':month}).json() == []
    current['company_ids'] = [employee_company(first)]
    assert client.get(base+'/contributions', params={'month':month}).json()[0]['paid_on'] == month+'-20'
    assert client.post(base+'/contributions', json=payload).status_code == 403


def test_import_attendance_hours(monkeypatch):
    (first, user), _ = create_staff()
    current = set_actor(monkeypatch, user, ['enterprise-ledger.attendance.view','enterprise-ledger.attendance.operate'])
    current['company_ids'] = [employee_company(first)]
    header = client.get(base+'/attendance/template').content.decode('utf-8-sig').strip()
    assert header == '员工编号,日期,上班时间,下班时间,时长/H,加班时长/H,缺勤/H,状态,备注,上午下班时间,下午上班时间'
    url = base+f'/attendance/import?month={month}&form=csv'
    data = [header] + [f'{first},{month}-{i:02},09:00,18:00,{values},正常,样例'
                       for i, values in enumerate([',,','7.25,,','9,,','9.01,,','10,,','0,,','10,0,0'],1)]
    data.extend([f'{first},{month}-09,08:00,20:00,,,,正常,',
                 f'{first},{month}-10,08:00,19:00,,,,正常,',
                 f'{first},{month}-11,08:00,,,,,缺卡,',
                 f'{first},{month}-12,20:00,06:00,,,,夜班,',
                 f'{first},{month}-13,08:00,18:59,,,,正常,'])
    assert client.post(url,content='\n'.join(data).encode()).json() == {'count':12}
    for value in ['-1','25','abc','1.234','NaN']:
        assert client.post(url,content=(header+'\n'+f'{first},{month}-01,,,{value},,,,').encode()).status_code == 422
    workbook = Workbook()
    workbook.active.append(header.split(','))
    workbook.active.append([first, month+'-08', None, None, 6, 0, 1.5, '补卡', '确认'])
    output = BytesIO()
    workbook.save(output)
    assert client.post(url.replace('form=csv','form=xlsx'),content=output.getvalue()).json() == {'count':1}
    rows = client.get(base+'/attendance', params={'month':month,'employee_id':first}).json()
    assert [(r['hours'],r['overtime_hours'],r['absence_hours']) for r in rows[:8]] == [
        ('7.00','0.00','1.00'),('7.25','0.00','0.75'),('9.00','1.00','0.00'),('9.01','1.00','0.00'),
        ('10.00','2.00','0.00'),('0.00','0.00','8.00'),('10.00','0.00','0.00'),('6.00','0.00','1.50')]
    assert rows[7]['note'] == '确认'
    assert [(r['hours'],r['overtime_hours']) for r in rows[8:]] == [
        ('10.00','2.00'),('9.00','1.00'),('8.00','0.00'),('8.00','0.00'),('8.98','0.00')]
    current['permissions'] = ['enterprise-ledger.self.view']
    assert client.get(base+'/self',params={'month':month}).json()['rows'] == rows


def test_payroll_generation_tax_and_release(monkeypatch):
    (first,user),(other,_) = create_staff()
    csv = ('员工编号,日期,上班时间,下班时间,状态,备注\n'
           f'{first},{month}-01,08:00,20:00,正常,\n'
           f'{first},{month}-02,08:00,17:00,正常,').encode()
    assert client.post(base+f'/attendance/import?month={month}&form=csv',content=csv).status_code == 200
    amounts = dict(employee_id=first,month=month,social_base=5000,housing_base=5000,
                   social_employee_rate=10,housing_employee_rate=5,social_company_rate=20,housing_company_rate=7)
    assert client.post(base+'/contributions',json=amounts).status_code == 200
    actor = set_actor(monkeypatch,user,['enterprise-ledger.attendance.operate'])
    actor['company_ids'] = [employee_company(first)]
    url = base+f'/payslips/calculate?employee_id={first}&month={month}'
    body = dict(overtime_rate=50,expected_hours=160,peak=1000,heat=100,holiday=200,other=50,deductions=100)
    assert client.post(url,json=body).status_code == 403
    actor['permissions'] = ['enterprise-ledger.payslips.view','enterprise-ledger.payslips.operate','enterprise-ledger.self.view']
    assert client.get(base+f'/payslips/source?month={month}&employee_id={other}').status_code == 404
    assert client.post(url,json=body).status_code == 422
    body.update(prior_base=36000,prior_paid=1080)
    preview = client.post(url,json=body).json()
    assert preview['tax']=='56.88' and preview['net']=='5611.87', preview
    assert preview['social_company']=='1000.00'
    labels=[item['label'] for item in preview['lines']]
    company_line=preview['lines'][labels.index('社保（个人）')+1]
    assert company_line['label']=='公司社保（仅展示）' and company_line['display_only']
    assert company_line['amount']=='1000.00'
    download = base+'/self/payslip?month='+month
    assert client.get(download).status_code == 404
    publish = url+'&revision='+preview['revision']
    assert client.post(publish,json=dict(body,peak=0)).status_code == 409
    assert client.post(publish,json=body).status_code == 200
    assert client.post(publish,json=body).status_code == 409
    from pypdf import PdfReader
    pdf = PdfReader(BytesIO(client.get(download).content))
    assert '5611.87' in pdf.pages[0].extract_text()
    assert '公司社保（仅展示）' in pdf.pages[0].extract_text() and '1000.00' in pdf.pages[0].extract_text()
    for period in ['2026-12','2027-01']:
        source = client.get(base+f'/payslips/source?month={period}&employee_id={first}').json()
        assert source['prior']['paid'] == ('1136.88' if period=='2026-12' else '0')
    actor['company_ids'] = []
    assert client.post(url,json=body).status_code == 404
    assert client.get(download).status_code == 200


def test_flexible_shift():
    from app.enterprise_people import flexible_shift
    for start, end in [('08:00','18:00'),('09:25','19:25'),('10:00','20:00')]:
        assert flexible_shift(start, end) == (end+':00', '正常')
    assert flexible_shift('10:00', '19:59')[1] == '早退'
    assert flexible_shift('09:30', '21:00')[1] == '正常'
    assert flexible_shift('08:00', None)[1] == '缺卡'
    for start in ('07:59','10:01'):
        assert flexible_shift(start, '19:00')[1] == '上班时间待核对'


def test_optional_contribution_inputs():
    (employee, _), _ = create_staff()
    data = dict(employee_id=employee, month=month)
    url = base+'/contributions'
    assert client.post(url, json=data).json()['social_employee'] is None
    result = client.post(url, json=dict(data, social_base='5000', social_employee_rate='8',
                                       social_company_rate=' ', housing_base=None, housing_employee_rate='')).json()
    assert result['social_employee'] == '400.00'
    assert result['social_company'] is None and result['housing_employee'] is None
    source = client.get(base+'/payslips/source', params=data).json()
    assert '个人公积金' in source['missing'] and source['social'] == '400.00'
    assert client.post(url, json=dict(data, social_base=1000, social_employee_rate=0)).json()['social_employee'] == '0.00'
    assert client.post(url, json=dict(data, social_employee_rate=101)).status_code == 422


def test_employee_department():
    (first, _), _ = create_staff()
    url = base + f'/employees/{first}'
    profile = client.get(url).json()
    profile.pop('id')
    assert profile['department'] == ''
    for department in ('仓库', '办公室', '外包', ''):
        assert client.post(url, json=dict(profile, department=department)).status_code == 200
        assert client.get(url).json()['department'] == department
        assert client.get(base+'/employees').json()[0]['department'] == department
    assert client.post(url, json=dict(profile, department='未知')).status_code == 422


def test_employee_payment_details():
    (first, user), _ = create_staff()
    url = base + f'/employees/{first}'
    with Session.begin() as db:
        from app.store_credentials import encode, decode
        row = db.get(EnterpriseEmployee, first)
        row.encrypted = encode({**decode(row), 'social_number':'TEST-OLD'})
    data = client.get(url).json()
    assert 'social_number' not in data
    data.pop('id')
    data.update(bank_card_number='0012 3456', bank_name='样例银行', bank_branch='示例支行')
    assert client.post(url, json=data).status_code == 200
    saved = client.get(url).json()
    assert saved['bank_card_number'] == '00123456'
    assert saved['bank_name'] == '样例银行' and saved['bank_branch'] == '示例支行'
    for endpoint in ('employees','attendance/employees','contributions/employees','payslips/employees'):
        assert 'bank_' not in client.get(base+'/'+endpoint).text
    assert client.get(base+'/contributions/employees').json()[0]['computer_number'] == 'TEST-OLD'
    assert 'TEST-OLD' not in client.get(base+'/attendance/employees').text
    with Session() as db:
        assert '00123456' not in db.get(EnterpriseEmployee,first).encrypted
        assert not any('00123456' in str(a.detail) for a in db.scalars(select(AccessAudit)))


def test_five_insurance_items_and_payroll():
    (employee, _), _ = create_staff()
    params = dict(employee_id=employee, month=month)
    url = base+'/contributions'
    presets = client.get(url+'/rates').json()
    for tier, personal, employer in [('深户一档','1020.00','2380.00'),
                                     ('非深户一档','1020.00','2380.00'),
                                     ('非深户二档','870.00','1930.00')]:
        data = dict(params, social_base='10000', social_tier=tier, insurance_rates=presets[tier])
        result = client.post(url, json=data).json()
        assert (result['social_employee'], result['social_company']) == (personal, employer)
        assert result['insurance_amounts']['maternity_company'] == '50.00'
        assert client.get(base+'/payslips/source', params=params).json()['social'] == personal
    data.update(medical_base='8001', insurance_rates={'injury_company':'0.4'})
    result = client.post(url, json=data).json()
    assert result['insurance_amounts']['medical_employee'] == '40.01'
    assert result['insurance_amounts']['maternity_company'] == '40.01'
    assert result['insurance_amounts']['injury_company'] == '40.00'
    assert result['social_employee'] == '860.01'
    assert result['social_company'] == '1880.03'
    source = client.get(base+'/payslips/source',params=params).json()
    rows=source['insurance_breakdown']
    assert [(r['employee'],r['company']) for r in rows]==[
        ('800.00','1600.00'),('40.01','120.02'),('20.00','80.00'),(None,'40.01'),(None,'40.00')]
    from app.enterprise_payroll import render_pdf
    from pypdf import PdfReader
    preview=client.post(base+'/payslips/calculate',params=params,json=dict(expected_hours=200,
        overtime_rate=0,confirm_missing=True,prior_base=0,prior_paid=0)).json()
    assert preview['insurance_breakdown']==rows
    pdf=PdfReader(BytesIO(render_pdf(preview)))
    assert len(pdf.pages)==1
    content=pdf.pages[0].extract_text()
    assert all(r['label'] in content and r['company'] in content for r in rows)
    assert '实发工资' in content
    data['insurance_rates']['medical_employee'] = ''
    assert client.post(url, json=data).json()['social_employee'] is None


def test_unemployment_base_and_fallback():
    (employee, _), _ = create_staff()
    params = dict(employee_id=employee, month=month)
    data = dict(params, social_base='10000', social_tier='深户一档')
    url = base+'/contributions'
    result = client.post(url, json=dict(data, unemployment_base='2700')).json()
    assert result['insurance_amounts']['unemployment_employee'] == '5.40'
    assert result['insurance_amounts']['unemployment_company'] == '21.60'
    assert result['social_employee'] == '1005.40'
    assert result['social_company'] == '2321.60'
    assert client.get(url, params={'month':month}).json()[0]['unemployment_base'] == '2700'
    assert client.get(base+'/payslips/source', params=params).json()['social'] == '1005.40'
    for value, expected in [('', '20.00'), ('0', '0.00')]:
        result = client.post(url, json=dict(data, unemployment_base=value)).json()
        assert result['insurance_amounts']['unemployment_employee'] == expected
    assert client.post(url, json=dict(data, unemployment_base='-1')).status_code == 422


def test_payroll_summary_draft_attendance_scope_and_snapshot(monkeypatch):
    (first,user), _ = create_staff()
    params = dict(employee_id=first, month=month)
    url = base+'/payslips/summary?month='+month
    calc = base+'/payslips/calculate'
    data = dict(params, social_base=5000, social_tier='深户一档', unemployment_base=2700,
                housing_base=5000, housing_employee_rate=8)
    assert client.post(base+'/contributions', json=data).status_code == 200
    def punch(end):
        csv = ('员工编号,日期,上班时间,下班时间,状态,备注\n'
               f'{first},{month}-01,08:00,{end},正常,').encode()
        assert client.post(base+f'/attendance/import?month={month}&form=csv',content=csv).status_code == 200
    punch('20:00')
    actor = set_actor(monkeypatch,user,['enterprise-ledger.attendance.operate'])
    actor['company_ids'] = [employee_company(first)]
    assert client.get(url).status_code == 403
    actor['permissions'] = ['enterprise-ledger.payslips.view','enterprise-ledger.self.view']
    row, = client.get(url).json()
    assert row['pension']=='400.00' and row['medical']=='100.00' and row['unemployment']=='5.40'
    assert row.get('net') is None
    body = dict(overtime_rate=50,expected_hours=8,attendance_bonus=200,other_deduction=30,prior_base=0,prior_paid=0)
    assert client.post(calc,params=params,json=body).status_code == 403
    actor['permissions'].append('enterprise-ledger.payslips.operate')
    for invalid in ['0.5','1.25','11.7']:
        assert client.post(calc,params=params,json=dict(body,overtime_hours_override=invalid)).status_code==422
    manual = dict(body, overtime_hours_override='1.50', overtime_pay_override='0')
    preview = client.post(calc,params=params,json=manual).json()
    assert preview['absence']=='0.00' and preview['overtime']=='0.00' and preview['gross']=='5200.00'
    manual['overtime_pay_override']='81.25'
    preview = client.post(calc,params=params,json=manual).json()
    assert preview['gross']=='5281.25' and preview['overtime_hours']=='1.50'
    assert client.post(calc,params=dict(params,revision=preview['revision'],save_draft=True),json=manual).status_code==200
    row, = client.get(url).json()
    assert row['overtime_hours']=='1.50' and row['overtime']=='81.25'
    source = client.get(base+'/payslips/source',params=params).json()
    assert source['scheduled_hours']==200
    assert source['overtime_hours']=='2.00' and source['inputs']['overtime_pay_override']=='81.25'
    manual.pop('overtime_pay_override')
    assert client.post(calc,params=params,json=manual).json()['overtime']=='75.00'
    assert client.post(calc,params=params,json=dict(body,overtime_hours_override=0)).json()['overtime']=='0.00'
    assert client.post(calc,params=params,json=dict(body,overtime_pay_override=-1)).status_code==422
    def action(draft):
        preview = client.post(calc,params=params,json=body).json()
        save = dict(params,revision=preview['revision'],save_draft=draft)
        assert client.post(calc,params=save,json=body).status_code == 200
    action(True)
    row, = client.get(url).json()
    assert row['status']=='草稿' and row['full'] and row['bonus']=='200.00'
    assert row['gross']=='5300.00' and row['net']=='4364.60'
    assert client.get(base+'/self/payslip?month='+month).status_code==404
    admin = actor.copy()
    actor['is_admin']=True
    punch('17:00')
    actor.update(admin)
    row, = client.get(url).json()
    assert not row['full'] and row['absence']=='625.00' and row['bonus']=='0.00'
    for invalid in [-1,'0.001']:
        assert client.post(calc,params=params,json=dict(body,absence_override=invalid)).status_code==422
    body['absence_override']='0'
    action(True)
    row, = client.get(url).json()
    assert row['absence']=='0.00' and row['absence_hours']=='1.00' and row['gross']=='5000.00'
    assert client.get(base+'/payslips/source',params=params).json()['inputs']['absence_override']=='0'
    body['absence_override']='10.50'
    preview = client.post(calc,params=params,json=body).json()
    assert preview['gross']=='4989.50' and preview['absence']=='10.50'
    assert next(line['amount'] for line in preview['lines'] if line['label']=='缺勤扣款')=='-10.50'
    del body['absence_override']
    assert client.post(calc,params=params,json=body).json()['absence']=='625.00'
    body['absence_override']='10.50'
    action(False)
    actor['is_admin']=True
    punch('20:00')
    actor.update(admin)
    row, = client.get(url).json()
    assert row['status']=='已发布' and row['absence']=='10.50'
    actor['company_ids']=[]
    assert client.get(url).json()==[]


def test_attendance_bonus_three_late_days_and_hours():
    (employee,_), _ = create_staff()
    url = base+f'/payslips/calculate?month={month}&employee_id={employee}'
    body = dict(overtime_rate=50, expected_hours=32, prior_paid=0, prior_base=0, confirm_missing=True)
    def preview(start, end, status='正常'):
        csv = ('员工编号,日期,上班时间,下班时间,状态,备注\n'
               f'{employee},{month}-01,10:20,20:20,迟到,\n'
               f'{employee},{month}-02,10:10,20:10,正常,\n'
               f'{employee},{month}-03,09:00,19:00,迟到,\n'
               f'{employee},{month}-04,{start},{end},{status},').encode()
        assert client.post(base+f'/attendance/import?month={month}&form=csv',content=csv).status_code == 200
        return client.post(url,json=body).json()
    result = preview('10:00','20:00')
    assert result['full'] and result['late_count']==3 and result['bonus']=='200.00'
    result = preview('10:01','20:01')
    assert result['late_count']==4 and result['bonus']=='0.00'
    assert not preview('10:00','19:59')['full']
    body['attendance_bonus'] = 300
    assert preview('08:00','18:00')['bonus']=='300.00'


def test_monthly_attendance_defaults_to_authorized_employees(monkeypatch):
    (first, user), (second, _) = create_staff()
    csv = ('员工编号,日期,上班时间,下班时间,状态,备注\n'
           f'{second},{month}-01,09:00,19:00,正常,\n'
           f'{first},{month}-02,08:00,18:00,正常,\n'
           f'{first},{month}-01,08:30,18:30,正常,').encode()
    url = base+'/attendance'
    assert client.post(url+f'/import?month={month}&form=csv',content=csv).status_code == 200
    def rows():
        return client.get(url, params={'month':month}).json()
    assert [(r['employee_id'],r['date']) for r in rows()] == [
        (first,month+'-01'), (first,month+'-02'), (second,month+'-01')]
    assert client.get(url, params={'month':'2026-10'}).json() == []
    actor = set_actor(monkeypatch,user,['enterprise-ledger.attendance.view'])
    actor['company_ids'] = [employee_company(second)]
    assert [r['employee_id'] for r in rows()] == [second]
    assert client.get(url,params={'month':month,'employee_id':first}).status_code == 404
    actor['company_ids'] = []
    assert rows() == []
    actor['permissions'] = ['enterprise-ledger.self.view']
    assert client.get(url,params={'month':month}).status_code == 403


def test_lunch_credit_and_monthly_hours():
    from app.enterprise_people import flexible_shift
    for back,end in [('13:20','18:00'),('13:30','18:00'),('13:31','18:01'),
                     ('13:59','18:29'),('14:00','18:30'),('14:01','18:30'),(None,'18:30')]:
        assert flexible_shift('08:30',end,back) == (end+':00','正常')
    (employee,_), _ = create_staff()
    url = base+'/attendance'
    header = client.get(url+'/template').content.decode('utf-8-sig').strip()
    data = [header,
            f'{employee},{month}-01,08:30,18:00,,,,出勤,,12:05,13:30',
            f'{employee},{month}-02,08:30,18:00,,,,出勤,,12:05,13:31',
            f'{employee},{month}-03,08:30,19:00,,,,出勤,,12:05,13:29',
            f'{employee},{month}-04,08:30,19:00,7,0,1,手填,,,13:30',
            f'{employee},{month}-05,,18:00,,,,缺卡,,12:00,13:30']
    result = client.post(url+f'/import?month={month}&form=csv',content='\n'.join(data).encode())
    assert result.json()=={'count':5}
    rows = client.get(url,params={'month':month}).json()
    assert rows[0]['hours']=='8.00' and rows[0]['shift_result']=='正常'
    assert rows[1]['absence_hours']=='0.02' and rows[1]['shift_result']=='早退'
    assert rows[2]['overtime_hours']=='1.00'
    assert rows[3]['hours']=='7.00' and rows[3]['absence_hours']=='1.00'
    assert rows[4]['hours']=='8.00' and rows[4]['shift_result']=='缺卡'
    source = client.get(base+'/payslips/source',params={'month':month,'employee_id':employee}).json()
    assert source['actual_hours']=='39.98' and source['absence_hours']=='1.02'


def test_daily_overtime_steps():
    from app.enterprise_people import Punch, attendance_hours, saved_payroll_inputs
    for end, expected in [('18:59:59','0.00'), ('19:00','1.00'), ('19:29:59','1.00'),
                          ('19:30','1.50'), ('19:59','1.50'), ('20:00','2.00')]:
        assert attendance_hours(Punch(check_in='08:00',check_out=end))['overtime_hours']==expected
    assert saved_payroll_inputs({'overtime_hours_override':'11.7'})['overtime_hours_override']=='11.50'
    header = client.get(base+'/attendance/template').content.decode('utf-8-sig').strip()
    csv = (header+'\n1,2026-11-01,08:00,19:42,,1.7,,正常,').encode()
    response = client.post(base+'/attendance/import?month=2026-11&form=csv',content=csv)
    assert response.status_code==422 and '半小时' in response.json()['detail']


def test_single_rest_day_calendar():
    from app.enterprise_people import scheduled_hours
    assert scheduled_hours('2026-11') == 25*8
    assert scheduled_hours('2026-02') == 20*8
    assert scheduled_hours('2026-04') == 26*8  # Qingming is Sunday
    assert scheduled_hours('2026-05') == 24*8
    assert scheduled_hours('2026-10') == 24*8
    assert scheduled_hours('2028-02') == 25*8
    assert scheduled_hours('2028-10') == 24*8  # Oct 1 Sunday, Oct 3 Mid-Autumn
    assert scheduled_hours('2024-01') is None


def test_withdraw_payslip_and_backfill(monkeypatch):
    (first,user), _ = create_staff()
    url = base+'/payslips/'
    body = dict(expected_hours=200,overtime_rate=20,confirm_missing=True,prior_base=0,prior_paid=0,peak=80)
    def save(m, draft=False):
        params = dict(employee_id=first,month=m)
        preview = client.post(url+'calculate',params=params,json=body).json()
        return client.post(url+'calculate',params=dict(params,revision=preview['revision'],save_draft=draft),json=body)
    dec = '2026-12'
    assert save(dec).status_code==200
    assert save(month, True).status_code==200
    assert save(month).status_code==409
    row = next(r for r in client.get(url+'summary?month='+dec).json() if r['employee_id']==first)
    params = dict(employee_id=first,month=dec,revision=row['revision'])
    actor = set_actor(monkeypatch,user,['enterprise-ledger.payslips.view','enterprise-ledger.self.view'])
    actor['company_ids']=[employee_company(first)]
    download = base+'/self/payslip?month='+dec
    assert client.get(download).status_code==200
    assert client.post(url+'withdraw',params=params).status_code==403
    actor['permissions'].append('enterprise-ledger.payslips.operate')
    actor['company_ids']=[]
    assert client.post(url+'withdraw',params=params).status_code==404
    actor['company_ids']=[employee_company(first)]
    assert client.post(url+'withdraw',params=dict(params,revision='stale')).status_code==409
    assert client.post(url+'withdraw',params=params).status_code==200
    assert client.post(url+'withdraw',params=params).status_code==409
    assert client.get(download).status_code==404
    assert client.get(url+'source',params=params).json()['inputs']['peak']=='80'
    assert save(month).status_code==200
    assert client.get(url+'source',params=params).json()['prior'] is not None
    assert save(dec).status_code==200
    nov = client.get(url+'summary?month='+month).json()[0]
    assert client.post(url+'withdraw',params=dict(params,month=month,revision=nov['revision'])).status_code==409


def test_company_social_is_display_only():
    from app.enterprise_people import PayrollInputs, compute_payroll
    source = dict(salary='6000', overtime_hours='1', absence_hours='0', days=25,
                  actual_hours='200', late_count=0, social='500', housing='100',
                  prior=dict(base='10000',paid='300',relief='0'))
    opts = PayrollInputs(expected_hours=200, overtime_rate=20)
    blank = compute_payroll(source, opts)
    for value in ('0.00','1364.30'):
        result = compute_payroll(dict(source, social_company=value), opts)
        for key in ('gross','tax','cumulative','net'):
            assert result[key]==blank[key]
        assert [r['amount'] for r in result['lines'] if r.get('display_only')]==[value]
    assert [r['amount'] for r in blank['lines'] if r.get('display_only')]==['—']
