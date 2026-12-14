import base64
from decimal import Decimal
from importlib import import_module
from io import BytesIO, StringIO
from uuid import uuid4

from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from PIL import Image

from app import auth
from app.main import app

client = TestClient(app, headers={'X-ERP-Client': 'web'})
base = '/api/enterprise-ledger'
day = '2026-12-10'


def post(path, **body):
    response = client.post(base + path, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def book_company(book_id):
    from app.db import Session
    from app.models import EnterpriseBook
    with Session() as db:
        return db.get(EnterpriseBook, book_id).company_id


def create_books():
    company = post('/settings/companies', name='Test operations company', store='DemoStoreA')['id']
    fields = {'company_id': company, 'opening_balance': '0.00'}
    gbp = post('/settings/books', name='FX', currency='GBP', **fields)['id']
    cny = post('/settings/books', name='FX', currency='CNY', **fields)['id']
    bank = post('/settings/books', name='Bank', currency='CNY', **fields)['id']
    return gbp, cny, bank


def entry(book_id, kind, amount, category, **extra):
    return {'request_id': str(uuid4()), 'book_id': book_id, 'kind': kind, 'posted_on': day,
            'amount': amount, 'category': category, **extra}


def balances():
    return {book['id']: Decimal(book['balance']) for book in client.get(base+'/overview').json()['books']}


def test_company_fund_flow_and_public_category_totals():
    gbp, cny, bank = create_books()
    post('/entries', **entry(gbp, 'income', '1000', '平台回款'))
    post('/entries', **entry(gbp, 'exchange', '1000', '换汇', to_book_id=cny,
                             received_amount='9200', received_on=day, is_public=True))
    transfer = post('/entries', **entry(cny, 'transfer', '9200', '转对公', to_book_id=bank))['id']
    assert balances() == {gbp: 0, cny: 0, bank: 0}
    incoming = client.get(base+'/entries', params={'book_id': bank}).json()['rows'][0]
    assert incoming['id'] == transfer and incoming['received_on'] is None
    post(f'/entries/{transfer}/receive', received_on=day)
    post(f'/entries/{transfer}/receive', received_on=day)
    expense = entry(bank, 'expense', '3000', '仓租', is_public=True, counterparty='物业公司')
    row = post('/entries', **expense)
    assert post('/entries', **expense) == row
    assert client.post(base+'/entries', json={**expense, 'amount': '4000'}).status_code == 409
    assert balances() == {gbp: 0, cny: 0, bank: 6200}
    result = client.get(base+'/entries', params={'public_only': True, 'start': day, 'end': day, 'page_size': 1}).json()
    assert result['total'] == 2 and len(result['rows']) == 1
    assert result['rows'][0]['counterparty'] == '物业公司'
    item, = result['summary']
    assert (item['category'], item['currency'], Decimal(item['net']), Decimal(item['income'])) == ('仓租','CNY',3000,0)
    post(f"/entries/{row['id']}/details", category='仓租', note='reviewed', is_public=False)
    result = client.get(base+'/entries', params={'public_only': True}).json()
    assert result['total'] == 1 and not result['summary']
    assert balances()[bank] == 6200
    bank_rows = client.get(base+'/entries', params={'book_id': bank}).json()['rows']
    assert next(item for item in bank_rows if item['id'] == row['id'])['counterparty'] == '物业公司'


def test_receipts_are_private_and_reject_non_images(monkeypatch):
    _, _, bank = create_books()
    row = post('/entries', **entry(bank, 'expense', '35', '办公'))['id']
    upload = f'/entries/{row}/receipts'
    assert client.post(base+upload, json={'content':'PHN2Zy8+'}).status_code == 422
    snapshot = BytesIO()
    Image.new('RGB', (8, 8), 'white').save(snapshot, 'PNG')
    image = post(upload, content=base64.b64encode(snapshot.getvalue()).decode())
    response = client.get(image['url'])
    assert response.status_code == 200 and response.headers['content-type'] == 'image/webp'
    assert response.headers['cache-control'] == 'no-store'
    assert client.get(base+'/entries', params={'book_id': bank}).json()['rows'][0]['receipts'] == [image]

    member = {'id':1,'username':'member','is_admin': False, 'company_ids': [book_company(bank)], 'stores':['DemoStoreA'],'permissions':['enterprise-ledger.view']}
    monkeypatch.setattr(auth, 'resolve_session', lambda _: member)
    assert client.get(image['url']).status_code == 200
    assert client.post(base+upload, json={'content':'PHN2Zy8+'}).status_code == 403
    assert client.post(base+'/settings/companies', json={'name':'Other'}).status_code == 403
    member['permissions'] = []
    assert client.get(image['url']).status_code == 403


def test_cross_company_transfer_and_changing_used_currency_are_blocked():
    _, cny, bank = create_books()
    company = post('/settings/companies', name='Other company', store='DemoStoreB')['id']
    other = post('/settings/books', company_id=company, name='Other bank', currency='CNY')['id']
    data = entry(cny, 'transfer', '25', '资金划拨', to_book_id=other)
    assert client.post(base+'/entries', json=data).status_code == 422
    post('/entries', **entry(bank, 'income', '50', '其他'))
    used = next(row for row in client.get(base+'/overview').json()['books'] if row['id']==bank)
    assert used['has_entries']
    assert client.post(base+f'/settings/books/{bank}', json={
        'company_id': used['company_id'], 'name': used['name'], 'currency': 'GBP', 'opening_balance': '0',
    }).status_code == 409


def test_migration_upgrade_generates_postgresql_schema_offline(monkeypatch):
    sql = StringIO()
    context = MigrationContext.configure(dialect_name='postgresql', opts={'as_sql': True, 'output_buffer': sql})
    module = import_module('migrations.versions.0069_enterprise_ledger')
    monkeypatch.setattr(module, 'op', Operations(context))
    module.upgrade()
    assert 'CREATE TABLE enterprise_entries' in sql.getvalue()
    assert 'CREATE TABLE enterprise_receipts' in sql.getvalue()
    assert 'CREATE INDEX ix_enterprise_entries_to_book_id' in sql.getvalue()


def test_add_eur_to_existing_account_and_list_internal_exchange_once():
    company = post('/settings/companies', name='Multi-currency company', store='DemoStoreA')['id']
    gbp = post('/settings/books', company_id=company, name='FX', currency='GBP', opening_balance='100')['id']
    original = post('/entries', **entry(gbp, 'income', '100', '平台回款'))['id']
    balances_config = [{'currency': 'GBP', 'opening_balance': '100'}, {'currency': 'EUR', 'opening_balance': '35'}]
    account = {'company_id': company, 'name': 'FX', 'balances': balances_config}
    assert post(f'/settings/accounts/{gbp}', **account)['id'] == gbp

    grouped = client.get(base+'/overview').json()['books']
    assert {wallet['name'] for wallet in grouped} == {'FX'}
    eur = next(wallet['id'] for wallet in grouped if wallet['currency'] == 'EUR')
    swap = post('/entries', **entry(gbp, 'exchange', '50', '换汇', to_book_id=eur,
                                  received_amount='60', received_on=day))['id']
    assert balances() == {gbp: 150, eur: 95}
    response = client.get(base+'/entries', params={'account_id': gbp})
    assert response.status_code == 200
    assert [row['id'] for row in response.json()['rows']] == [swap, original]
    assert client.post(base+f'/settings/accounts/{gbp}', json={**account, 'balances': balances_config[1:]}).status_code == 409
    assert client.post(base+f'/settings/accounts/{gbp}', json={**account, 'balances': [
        {**balances_config[0], 'opening_balance': '0'}, balances_config[1],
    ]}).status_code == 409
    assert post(f'/settings/accounts/{gbp}', **{**account, 'name': 'Renamed FX'})['id'] == gbp
    assert balances() == {gbp: 150, eur: 95}


def test_company_isolation_and_cross_company_public_directory(monkeypatch):
    from app.db import Session
    from app.enterprise_ledger_models import EnterpriseCompany

    first, _, _ = create_books()
    second_company = post('/settings/companies', name='Company B', store='DemoStoreB')['id']
    second = post('/settings/books', company_id=second_company, name='Private bank', currency='EUR')['id']
    post('/entries', **entry(first, 'income', '50', '平台回款'))
    private = post('/entries', **entry(second, 'expense', '100', '工资'))['id']
    shared = post('/entries', **entry(second, 'expense', '20', '仓租', is_public=True))['id']
    snapshot = BytesIO()
    Image.new('RGB', (8, 8), 'white').save(snapshot, 'PNG')
    content = base64.b64encode(snapshot.getvalue()).decode()
    private_receipt = post(f'/entries/{private}/receipts', content=content)['url']
    shared_receipt = post(f'/entries/{shared}/receipts', content=content)['url']
    with Session.begin() as db:
        db.add(EnterpriseCompany(name='Legacy unbound company'))

    member = {'id': 9, 'username': 'store-a', 'is_admin': False, 'company_ids': [book_company(first)], 'stores': ['DemoStoreA'],
              'permissions': ['enterprise-ledger.view', 'enterprise-ledger.operate',
                              'enterprise-ledger.settings.view', 'enterprise-ledger.settings.operate']}
    monkeypatch.setattr(auth, 'resolve_session', lambda _: member)
    visible = client.get(base+'/overview').json()
    assert [company['store'] for company in visible['companies']] == ['DemoStoreA']
    assert all(book['id'] != second for book in visible['books'])
    assert client.get(base+'/entries', params={'account_id': first}).json()['total'] == 1
    assert client.get(base+'/entries', params={'account_id': second}).json()['total'] == 0
    assert client.get(base+'/entries', params={'book_id': second}).json()['total'] == 0
    assert client.get(base+'/entries', params={'public_only': 'yes'}).status_code == 403
    assert client.get(shared_receipt).status_code == 404
    assert client.post(base+f'/settings/companies/{second_company}',
                       json={'name': 'Company B', 'store': 'DemoStoreA'}).status_code == 403
    assert client.post(base+'/settings/companies',
                       json={'name': 'Other company', 'store': 'DemoStoreB'}).status_code == 403
    assert client.post(base+'/entries', json=entry(second, 'expense', '7', '其他')).status_code == 404

    member['permissions'].append('enterprise-ledger.public.view')
    data = client.get(base+'/entries', params={'public_only': 'true'}).json()
    assert [(row['id'], row['editable'], row['company_name']) for row in data['rows']] == [(shared, False, 'Company B')]
    assert [(row['currency'], row['net']) for row in data['summary']] == [('EUR', '20.00')]
    assert client.get(base+'/public-companies').json() == [{'id': second_company, 'name': 'Company B'}]
    assert client.get(base+'/entries', params={'public_only': 'true', 'book_id': second}).status_code == 422
    assert client.get(shared_receipt).status_code == 200
    assert client.get(private_receipt).status_code == 404
    assert client.post(base+f'/entries/{shared}/details',
                       json={'category': '仓租', 'is_public': False}).status_code == 404
    assert client.post(base+f'/entries/{shared}/receipts', json={'content': content}).status_code == 404

    member['company_ids'] = [second_company]
    previous = member['permissions']
    member['permissions'] = ['enterprise-ledger.public.view']
    assert client.get(base+'/overview').status_code == 403
    assert client.get(base+'/entries', params={'book_id': second}).status_code == 403
    assert client.get(base+'/entries', params={'public_only': 'true'}).json()['total'] == 1
    assert client.get(base+'/public-companies').status_code == 200
    assert client.get(shared_receipt).status_code == 200
    assert client.get(private_receipt).status_code == 404
    member['permissions'] = previous
    post(f'/entries/{shared}/details', category='仓租', is_public=False)
    member['company_ids'] = []
    assert client.get(shared_receipt).status_code == 404
    assert client.get(base+'/entries', params={'public_only': 'true'}).json()['total'] == 0


def test_legacy_settings_grants_stay_inactive_and_new_permissions_are_independent(monkeypatch):
    from app.permissions import CATALOG, normalize

    entries = [(item['tab'], item['parent']) for item in CATALOG if item['menu'] == '企业管理']
    assert entries == [(tab, None) for tab in (
        '企业账本', '公共支出', '企业信息', '企业 MCP 新增', '员工', '考勤管理', '薪酬及工资条管理', '社保公积金', '本人考勤及工资条',
    )]
    assert normalize(['enterprise-ledger.public.view', 'enterprise-ledger.settings.operate', 'enterprise-ledger.book-settings.view']) == [
        'enterprise-ledger.public.view',
    ]
    assert normalize(['enterprise-ledger.company.operate']) == [
        'enterprise-ledger.company.operate', 'enterprise-ledger.company.view',
    ]
    assert normalize(['enterprise-ledger.operate']) == ['enterprise-ledger.operate', 'enterprise-ledger.view']

    company = post('/settings/companies', name='Existing company', store='DemoStoreA')['id']
    member = {'id': 9, 'username': 'member', 'is_admin': False, 'company_ids': [company], 'stores': ['DemoStoreA'],
              'permissions': ['enterprise-ledger.view', 'enterprise-ledger.settings.view',
                              'enterprise-ledger.settings.operate']}
    monkeypatch.setattr(auth, 'resolve_session', lambda _: member)
    assert client.get(base+'/overview').json()['companies'][0]['id'] == company
    assert client.post(base+f'/settings/companies/{company}',
                       json={'name': 'Rename attempt', 'store': 'DemoStoreA'}).status_code == 403
    assert client.post(base+'/settings/books',
                       json={'company_id': company, 'name': 'Bank', 'currency': 'CNY'}).status_code == 403
    assert client.post(base+'/settings/accounts',
                       json={'company_id': company, 'name': 'Bank',
                             'balances': [{'currency': 'CNY'}]}).status_code == 403


def test_all_books_type_filter_and_chart_respect_store_scope(monkeypatch):
    gbp, cny, bank = create_books()
    owns_company = next(book['company_id'] for book in client.get(base+'/overview').json()['books'] if book['id'] == gbp)
    other_company = post('/settings/companies', name='Other company', store='DemoStoreB')['id']
    other = post('/settings/books', company_id=other_company, name='Other bank', currency='CNY')['id']
    post('/entries', **entry(gbp, 'income', '100', '回款'))
    post('/entries', **entry(cny, 'transfer', '10', '转对公', to_book_id=bank))
    post('/entries', **entry(bank, 'expense', '5', '办公'))
    post('/entries', **entry(other, 'expense', '40', '办公'))

    all_rows = client.get(base+'/entries').json()
    assert all_rows['total'] == 4
    assert all_rows['type_counts'] == {'income': 1, 'transfer': 1, 'expense': 2}
    filtered = client.get(base+'/entries', params={'company_id': owns_company, 'kind': 'expense'}).json()
    assert filtered['total'] == 1 and filtered['rows'][0]['book_id'] == bank
    assert filtered['type_counts'] == {'income': 1, 'transfer': 1, 'expense': 1}
    scoped_book = client.get(base+'/entries', params={'account_id': gbp, 'kind': 'transfer'}).json()
    assert scoped_book['total'] == 1 and scoped_book['type_counts'] == {'income': 1, 'transfer': 1}

    member = {'id': 9, 'username': 'store-a', 'is_admin': False, 'company_ids': [owns_company], 'stores': ['DemoStoreA'],
              'permissions': ['enterprise-ledger.view']}
    monkeypatch.setattr(auth, 'resolve_session', lambda _: member)
    member_rows = client.get(base+'/entries').json()
    assert member_rows['total'] == 3 and member_rows['type_counts'] == filtered['type_counts']
    assert client.get(base+'/entries', params={'company_id': other_company}).json()['total'] == 0



def test_category_partial_search_filters_rows_and_aggregates():
    _, _, bank = create_books()
    matching = post('/entries', **entry(bank, 'expense', '20', '仓租 Warehouse', is_public=True))['id']
    post('/entries', **entry(bank, 'expense', '30', '仓库人工', is_public=True))
    post('/entries', **entry(bank, 'expense', '40', '折扣 10%'))
    response = client.get(base+'/entries', params={'category': '  house  ', 'kind': 'expense'})
    assert response.status_code == 200
    result = response.json()
    assert [row['id'] for row in result['rows']] == [matching]
    assert result['total'] == 1 and result['type_counts'] == {'expense': 1}
    public = client.get(base+'/entries', params={'public_only': True, 'category': '仓租'}).json()
    assert public['total'] == 1 and public['summary'][0]['category'] == '仓租 Warehouse'
    percent = client.get(base+'/entries', params={'category': '%'}).json()
    assert [row['category'] for row in percent['rows']] == ['折扣 10%']



def test_optional_times_follow_the_current_account_and_sort():
    _, sender, bank = create_books()
    late = entry(bank, 'income', '10', '晚间回款', posted_time='19:30')
    early = entry(bank, 'income', '5', '上午回款', posted_time='08:10')
    unknown = entry(bank, 'income', '2', '仅日期')
    for body in (late, early, unknown):
        post('/entries', **body)
    transfer = entry(sender, 'transfer', '30', '划拨', to_book_id=bank, posted_time='09:10')
    identifier = post('/entries', **transfer)['id']
    assert client.post(base+f'/entries/{identifier}/receive', json={
        'received_on': day, 'received_time': '08:00',
    }).status_code == 422
    post(f'/entries/{identifier}/receive', received_on=day, received_time='11:45')
    incoming = client.get(base+'/entries', params={'book_id': bank}).json()['rows']
    assert [row['time'] for row in incoming] == ['19:30:00', '11:45:00', '08:10:00', None]
    params = {'account_id': bank, 'date_order': 'asc', 'page_size': 2}
    first = client.get(base+'/entries', params=params).json()['rows']
    second = client.get(base+'/entries', params={**params, 'page': 2}).json()['rows']
    assert [row['time'] for row in first] == ['08:10:00', '11:45:00']
    assert [row['time'] for row in second] == ['19:30:00', None]
    outgoing = client.get(base+'/entries', params={'account_id': sender}).json()['rows']
    assert outgoing[0]['time'] == '09:10:00'
    assert post('/entries', **transfer)['id'] == identifier


def test_full_edit_changes_both_balances_and_reconciliation_locks_all_writes():
    gbp, cny, bank = create_books()
    initial = entry(bank, 'expense', '30', '仓租', counterparty='Vendor')
    identifier = post('/entries', **initial)['id']
    other = post('/entries', **entry(bank, 'income', '50', '回款'))['id']
    image = BytesIO()
    Image.new('RGB', (8, 8), 'white').save(image, 'PNG')
    content = base64.b64encode(image.getvalue()).decode()
    proof = post(f'/entries/{identifier}/receipts', content=content)
    kept = post(f'/entries/{identifier}/receipts', content=content)
    row = next(row for row in client.get(base+'/entries').json()['rows'] if row['id'] == identifier)
    new_values = entry(gbp, 'exchange', '20', '换汇', to_book_id=bank, posted_time='10:00',
                       received_on=day, received_time='10:30', received_amount='180', note='更正', is_public=True)
    new_values.pop('request_id')
    changes = {**new_values, 'revision':row['revision'], 'remove_receipt_ids':[proof['id']]}
    post(f'/entries/{identifier}/edit', **changes)
    assert balances() == {gbp: -20, cny: 0, bank: 230}
    assert client.get(proof['url']).status_code == 404 and client.get(kept['url']).status_code == 200
    assert client.post(base+f'/entries/{identifier}/edit', json=changes).status_code == 409
    updated = next(row for row in client.get(base+'/entries').json()['rows'] if row['id'] == identifier)
    assert updated['received_time'] == '10:30:00' and updated['is_public']
    assert post('/entries/reconcile', ids=[identifier, other]) == {'changed':2}
    assert post('/entries/reconcile', ids=[identifier]) == {'changed':0}
    locked = next(row for row in client.get(base+'/entries').json()['rows'] if row['id'] == identifier)
    assert locked['reconciled_at'] and not locked['editable']
    assert client.post(base+f'/entries/{identifier}/edit', json={
        **changes, 'revision':locked['revision'], 'remove_receipt_ids':[kept['id']],
    }).status_code == 409
    assert client.post(base+f'/entries/{identifier}/details', json={'category':'改分类','is_public':False}).status_code == 409
    assert client.post(base+f'/entries/{identifier}/receipts', json={'content':content}).status_code == 409
    assert client.get(kept['url']).status_code == 200
    transfer = post('/entries', **entry(cny, 'transfer', '25', '转对公', to_book_id=bank))['id']
    post('/entries/reconcile', ids=[transfer])
    assert client.post(base+f'/entries/{transfer}/receive', json={'received_on': day}).status_code == 409


def test_edit_enforces_company_scope_and_reconciliation_requires_finance_grant(monkeypatch):
    _, _, own = create_books()
    company = post('/settings/companies', name='Another company', store='DemoStoreB')['id']
    other_book = post('/settings/books', company_id=company, name='Other bank', currency='CNY')['id']
    own_entry = post('/entries', **entry(own, 'expense', '20', '其他'))['id']
    other_entry = post('/entries', **entry(other_book, 'income', '50', '回款', is_public=True))['id']
    actor = {'id':9,'username':'member','is_admin': False, 'company_ids': [book_company(own)], 'stores':['DemoStoreA'],
             'permissions':['enterprise-ledger.view','enterprise-ledger.operate','enterprise-ledger.public.view']}
    monkeypatch.setattr(auth, 'resolve_session', lambda _: actor)
    data = client.get(base+'/entries').json()['rows'][0]
    changes = entry(other_book, 'income', '55', '回款')
    changes.pop('request_id')
    assert client.post(base+f'/entries/{own_entry}/edit', json={**changes,'revision':data['revision']}).status_code == 404
    assert client.post(base+'/entries/reconcile', json={'ids':[own_entry,other_entry]}).status_code == 403
    assert client.post(base+'/entries/reconcile', json={'ids':[own_entry]}).status_code == 403
    assert client.get(base+'/entries').json()['rows'][0]['reconciled_at'] is None
    assert client.get(base+'/entries',params={'public_only':True}).json()['rows'][0]['editable'] is False
    actor['permissions'].remove('enterprise-ledger.operate')
    actor['permissions'].append('enterprise-ledger.reconcile')
    row = client.get(base+'/entries').json()['rows'][0]
    assert row['reconcilable'] and not row['editable']
    assert client.post(base+'/entries/reconcile', json={'ids':[own_entry,other_entry]}).status_code == 404
    assert client.get(base+'/entries').json()['rows'][0]['reconciled_at'] is None
    assert post('/entries/reconcile', ids=[own_entry]) == {'changed':1}


def test_payer_payee_partial_search_respects_the_actual_direction():
    gbp, cny, bank = create_books()
    cash = post('/entries', **entry(gbp, 'income', '500', '回款', counterparty='Amazon'))['id']
    spending = post('/entries', **entry(bank, 'expense', '20', '办公', counterparty='Example 10%'))['id']
    transfer = post('/entries', **entry(cny, 'transfer', '300', '转银行', to_book_id=bank, is_public=True))['id']
    for args, match in [
        ({'payer':' AMAZ ', 'payee':'fX'}, cash),
        ({'payer':'bank','payee':'10%'}, spending),
        ({'account_id':bank,'payer':'fx','payee':'bank'}, transfer),
        ({'public_only':True,'payer':'fx','payee':'bank'}, transfer),
    ]:
        data=client.get(base+'/entries',params=args)
        assert data.status_code==200
        assert [row['id'] for row in data.json()['rows']]==[match]
    assert client.get(base+'/entries',params={'payer':'bank','payee':'fx'}).json()['total']==0


def test_optional_account_number_matching_and_privacy(monkeypatch):
    from app.db import Session
    from app.enterprise_ledger_models import EnterpriseAccountNumber
    from app.models import AccessAudit

    company = post('/settings/companies', name='Account test company', store='DemoStoreA')['id']
    number = '0012 3456 7890'
    balances_config = [{'currency': 'CNY'}]
    target = post('/settings/accounts', company_id=company, name='Test bank one',
                  account_number=number, balances=balances_config)['id']
    source = post('/settings/accounts', company_id=company, name='Test bank two',
                  balances=balances_config)['id']
    assert post('/match-account', book_id=source, account_number='0012-3456-7890') == {
        'book_id':target,'name':'Test bank one',
    }
    assert post('/match-account', book_id=source, account_number='991234567890') == {'book_id':None}
    assert client.post(base+'/settings/accounts', json={
        'company_id':company,'name':'Duplicate','account_number':number,'balances':balances_config,
    }).status_code == 409
    with Session() as db:
        profile=db.get(EnterpriseAccountNumber,(company,'Test bank one'))
        assert b'001234567890' not in profile.encrypted_number
        from sqlalchemy import select
        audits=list(db.scalars(select(AccessAudit.detail).where(AccessAudit.action=='enterprise_account_save')))
        assert all('001234567890' not in str(item) and number not in str(item) for item in audits)
    overview=client.get(base+'/overview').json()
    assert next(row for row in overview['books'] if row['id']==target)['account_hint']=='•••• 7890'
    post(f'/settings/accounts/{target}', company_id=company,name='Renamed test bank',balances=balances_config)
    assert post('/match-account',book_id=source,account_number=number)['name']=='Renamed test bank'
    foreign=post('/settings/accounts', company_id=company, name='EUR wallet', balances=[{'currency':'EUR'}])['id']
    assert client.post(base+'/match-account',json={'book_id':foreign,'account_number':number}).status_code==422
    other_company=post('/settings/companies',name='Another test company',store='DemoStoreB')['id']
    other=post('/settings/accounts',company_id=other_company,name='Other bank',balances=balances_config)['id']
    assert post('/match-account',book_id=other,account_number=number)=={'book_id':None}

    member={'id':9,'username':'member','is_admin': False, 'company_ids': [company], 'stores':['DemoStoreA'],
            'permissions':['enterprise-ledger.view','enterprise-ledger.operate']}
    with monkeypatch.context() as patch:
        patch.setattr(auth,'resolve_session',lambda _:member)
        overview=client.get(base+'/overview').json()
        assert all('account_hint' not in row for row in overview['books'])
        assert client.post(base+'/match-account',json={'book_id':other,'account_number':number}).status_code==404
        assert post('/match-account',book_id=source,account_number=number)['book_id']==target
    post(f'/settings/accounts/{target}',company_id=company,name='Renamed test bank',
         balances=balances_config,account_number='')
    assert post('/match-account',book_id=source,account_number=number)=={'book_id':None}


def test_company_registration_and_multiselect_keep_permission_boundaries(monkeypatch):
    first = post('/settings/companies', name='Profile A', store='DemoStoreA',
                 license_number='TEST-LICENSE', address='Sample address', legal_representative='Sample person',
                 phone='TEST-PHONE', business_scope='Sample services', registered_capital='1200.00')['id']
    second = post('/settings/companies', name='Profile B', store='DemoStoreB')['id']
    third = post('/settings/companies', name='Profile C', store='DemoStoreC')['id']
    for company in (first, second, third):
        book = post('/settings/books', company_id=company, name='Bank', currency='CNY')['id']
        post('/entries', **entry(book, 'income', '1', '回款'))
    params = [('company_ids',first),('company_ids',third)]
    assert client.get(base+'/entries', params=params).json()['total'] == 2
    assert 'license_number' not in client.get(base+'/overview').json()['companies'][0]
    actor = {'id':9,'username':'member','is_admin': False, 'company_ids': [first,second], 'stores':['DemoStoreA','DemoStoreB'],
             'permissions':['enterprise-ledger.view','enterprise-ledger.company.view',
                            'enterprise-ledger.company.operate']}
    monkeypatch.setattr(auth, 'resolve_session', lambda _: actor)
    assert client.get(base+'/entries', params=params).json()['total'] == 1
    profiles = client.get(base+'/settings/companies').json()
    assert [profile['id'] for profile in profiles] == [first,second]
    assert profiles[0]['license_number'] == 'TEST-LICENSE'
    assert profiles[0]['registered_capital'] == '1200.00'
    post(f'/settings/companies/{first}', name='Profile A', store='DemoStoreA', address='Updated address')
    assert client.get(base+'/settings/companies').json()[0]['license_number'] == 'TEST-LICENSE'
    for endpoint, payload in (
        ('books', {'company_id':first,'name':'Denied','currency':'CNY'}),
        ('accounts', {'company_id':first,'name':'Denied','balances':[{'currency':'CNY'}]}),
    ):
        assert client.post(base+'/settings/'+endpoint,json=payload).status_code==403


def test_only_finance_role_can_receive_reconciliation_grant():
    from app.db import Session
    from app.models import User
    from app.access_models import UserRole
    from app.permissions import grants

    permissions = ['enterprise-ledger.reconcile']
    url = '/api/access/roles'
    assert client.post(url, json={'name':'Company manager','permissions':permissions}).status_code == 422
    role = client.post(url,json={'name':'财务','permissions':permissions})
    assert role.status_code == 200
    role_id = role.json()['id']
    assert client.post(url+f'/{role_id}',json={'name':'Company manager','permissions':permissions}).status_code == 422
    with Session.begin() as db:
        user=User(username='finance-fixture',password_hash='fixture',stores=['DemoStoreA'],default_store='DemoStoreA')
        db.add(user)
        db.flush()
        db.add(UserRole(user_id=user.id, role_id=role_id))
    assert grants(user.id)['permissions'] == ['enterprise-ledger.reconcile','enterprise-ledger.view']
