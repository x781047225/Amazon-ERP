from datetime import date,datetime
from decimal import Decimal
from uuid import uuid4
from fastapi.testclient import TestClient
from app import profit_analysis as p,finance_summary as f,auth
from app.db import Session
from app.main import app
from app.models import FinanceTransaction as T,FinanceSummaryJob as J,Listing,LocalProduct,ProductLink
from conftest import business_reader
FX={'currency':'GBP','rates':{'GBP':'1','CNY':'10','EUR':'1.2'},'date':'2026-12-09'}
def money(n,c='GBP'):return {'currencyAmount':n,'currencyCode':c}
def node(code,n,children=None):return {'breakdownType':code,'breakdownAmount':money(n),'breakdowns':children or []}
def item(sku,net,sales,fee,qty=1):return {'contexts':[{'sku':sku,'quantityShipped':qty}], 'totalAmount':money(net),'breakdowns':[node('ProductCharges',sales,[node('Principal',sales)]),node('Commission',fee,[node('Base',fee)])]}
def tx(ident,net,data,kind='Shipment',posted='2026-12-05T12:00:00+00:00',market='UK',status='RELEASED',store='DemoStoreA'):
 return T(store=store,transaction_id=ident,order_id='ORDER-'+ident,marketplace=market,status=status,posted_at=datetime.fromisoformat(posted),amount=net,currency='GBP',transaction_type=kind,data=data)
def result(monkeypatch):
 monkeypatch.setattr(p.exchange_rates,'snapshot',lambda *args:FX)
 with Session() as db:return p.calculate(db,'DemoStoreA','UK',date(2026,12,1),date(2026,12,7),'GBP')
def test_sku_split_refund_account_and_cost_reconcile(monkeypatch):
 with Session.begin() as db:
  l=Listing(store='DemoStoreA',marketplace='UK',sku='A',asin='ASIN-A',title='Product A',product_type='TOY',attributes={},listing_data={},fingerprint='x');product=LocalProduct(code='A',name='A',cost_cny=20);db.add_all([l,product]);db.flush();db.add(ProductLink(listing_pk=l.id,product_id=product.id,actor='test'))
  db.add(tx('sale',125,{'items':[item('A',90,100,-10,2),item('B',36,40,-4)]}))
  db.add(tx('refund',-45,{'items':[item('A',-45,-50,5)]},kind='Refund'))
  db.add(tx('ads',-8,{'description':'ProductAdsPayment'},kind='AdvertisingFee'))
  db.add(tx('storage',-3,{'description':'FBAStorageFee'},kind='StorageFee'))
  db.add(tx('transfer',-1000,{},kind='Disbursement'))
  db.add(tx('deferred',500,{'items':[item('A',500,500,0)]},status='DEFERRED'))
  db.add(tx('previous',45,{'items':[item('A',45,50,-5)]},posted='2026-11-28T12:00:00+00:00'))
  db.add(tx('outside',999,{},market='DE'));db.add(tx('other-store',999,{},store='DemoStoreB'))
 d=result(monkeypatch);rows={r['sku']:r for r in d['rows']};a=rows['A']['values'];b=rows['B']['values'];account=rows['']['values'];total=d['summary']
 assert a['c6']=='41.00'
 assert a['c13']=='50.00' and a['c177']=='10.00' and a['c201']=='-5.00'
 assert a['c171']=='5.00' and a['c18']=='1.00'
 assert b['c6']=='36.00' and b['c643'] is None
 assert account['c6']=='-12.00'
 assert total['c6']=='65.00' and total['c13']=='90.00' and total['c18']=='2.00'
 assert total['c171']=='9.00' and total['c397']=='8.00' and total['c234']=='3.00'
 assert total['c643'] is None
 assert total['c6']==str(sum(Decimal(r['values']['c6']) for r in d['rows']))
 assert sum(Decimal(x['values']['c6'] or 0) for x in d['points'])==Decimal('65')
 assert a['c9']=='-4.65'
 assert len(d['columns'])==633 and d['excluded']==1

def test_missing_fx_partial_item_attribution_and_no_fake_values(monkeypatch):
 with Session.begin() as db:
  d={'items':[item('A',50,50,0),item('B',50,50,0)]};d['items'][1].pop('totalAmount');db.add(tx('partial',100,d))
  bad=tx('fx',10,{'items':[item('C',10,10,0)]});bad.currency='XYZ';bad.data['items'][0]['totalAmount']=money(10,'XYZ');db.add(bad)
 d=result(monkeypatch);assert not any(r['sku'] in ('A','B','C') for r in d['rows'])
 assert d['summary']['c6'] is None
 assert d['summary']['c35'] is None
 assert d['summary']['c8'] is None

def test_precision_before_aggregation():
 fx={'currency':'GBP','rates':{'GBP':'1','EUR':'3'}}
 assert p.rounded(sum(p.amount(money('.01','EUR'),fx) for _ in range(3)))=='0.01'

def test_day_boundary_and_empty_period(monkeypatch):
 with Session.begin() as db:
  db.add(tx('before',10,{'items':[item('A',10,10,0)]},posted='2026-11-30T23:59:59+00:00'))
  db.add(tx('start',20,{'items':[item('A',20,20,0)]},posted='2026-12-01T00:00:00+00:00'))
  db.add(tx('end',30,{'items':[item('A',30,30,0)]},posted='2026-12-07T23:59:59+00:00'))
  db.add(tx('after',40,{'items':[item('A',40,40,0)]},posted='2026-12-08T00:00:00+00:00'))
 d=result(monkeypatch);assert d['summary']['c6']=='50.00';assert len(d['points'])==7
 with Session() as db:empty=p.calculate(db,'DemoStoreA','UK',date(2020,1,1),date(2020,1,2),'GBP')
 assert empty['rows']==[] and empty['summary']['c6'] is None

def test_clear_file_and_record_preserve_active_scope(monkeypatch,tmp_path):
 monkeypatch.setattr(f,'EXPORTS',tmp_path)
 done,active,other=[str(uuid4()) for _ in range(3)]
 with Session.begin() as db:
  for id,state,store in [(done,'succeeded','DemoStoreA'),(active,'running','DemoStoreA'),(other,'failed','DemoStoreB')]:db.add(J(id=id,store=store,marketplace='UK',start_date='2026-12-01',end_date='2026-12-07',currency='GBP',status=state,result={'private':True}))
 for id in [done,active,other]:(tmp_path/(id+'.xlsx')).write_bytes(b'test')
 monkeypatch.setattr(auth,'resolve_session',lambda r:{**business_reader(['finance.summary.operate']),'id':1,'username':'user','is_admin':False,'stores':['DemoStoreA']})
 with TestClient(app) as client:
  headers={'X-ERP-Client':'web'}
  assert client.post('/api/finance/summary/jobs/'+active+'/clear',json={},headers=headers).status_code==409
  assert client.post('/api/finance/summary/jobs/'+other+'/clear',json={},headers=headers).status_code==404
  assert client.post('/api/finance/summary/jobs/'+done+'/clear',json={},headers=headers).status_code==200
  assert client.get('/api/finance/summary/jobs/'+done+'/download').status_code==404
  assert client.get('/api/finance/analysis?store=DemoStoreB&start=2026-12-01&end=2026-12-07').status_code==403
 assert not (tmp_path/(done+'.xlsx')).exists()
 assert (tmp_path/(active+'.xlsx')).exists() and (tmp_path/(other+'.xlsx')).exists()
 with Session() as db:assert db.get(J,done) is None

def test_tax_parent_not_counted_as_sales_and_fee_parent_not_duplicated():
 data={'breakdowns':[node('ProductCharges',120,[node('Principal',100),node('OurPriceTax',20)]),node('MarketplaceFacilitatorVAT-Principal',-20),node('Commission',-10,[node('Base',-9),node('BaseTax',-1)])]}
 values,seen,missing=p.extract(data,Decimal('90'),'sales',FX)
 assert values[13]==100 and values[177]==10 and values[171]==10 and values[476]==0
 assert not missing

def test_all_report_tasks_remain_visible_until_cleared():
 with Session.begin() as db:
  db.add_all([J(id=str(uuid4()),store='DemoStoreA',marketplace='UK',start_date='2026-12-01',end_date='2026-12-07',currency='GBP',status='succeeded') for _ in range(101)])
 assert len(f.jobs('DemoStoreA'))==101

def test_amazon_ratio_denominators_and_negative_comparison():
 a=p.empty();old=p.empty()
 for k,v in [(6,'1095.47'),(13,'2625.6'),(14,'2670.83'),(177,'268.85')]:p.add(a,k,Decimal(v))
 a['units']=Decimal(286);a['refunds']=Decimal(5)
 for k,v in [(6,'-1'),(14,'2000'),(177,'200')]:p.add(old,k,Decimal(v))
 d=p.cells(a,old,Decimal('77726.21'),Decimal('50000'))
 assert d['c10']=='1.41'
 assert d['c181']=='10.07'
 assert d['c182']=='0.07'
 assert d['c9']=='-109647.00'
 assert d['c7']=='3.90' and d['c178']=='0.94'


def test_comparison_conversion_residue_and_large_amount():
 a=p.empty();old=p.empty()
 p.add(a,476,Decimal('0.98'));p.add(old,476,Decimal('6E-27'))
 assert p.cells(a,old)['c479'] is None
 assert p.change(Decimal('10'),Decimal('-2'))==Decimal('-600')
 assert p.rounded(Decimal('1.636621555446734630280906423E+28'))=='16366215554467346302809064230.00'
