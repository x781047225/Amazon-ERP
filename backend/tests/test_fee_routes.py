from unittest.mock import Mock
import pytest
from app import models,settings,fee_reports as reports,listing_metrics as metrics,refresh_fee_report
from app.db import Session
from test_listing import seed,payload
from test_listing_metrics import AT,tsv

HEADERS=['asin','sku','amazon-store','currency','expected-domestic-fulfilment-fee-per-unit','expected-efn-fulfilment-fee-per-unit-de','expected-efn-fulfilment-fee-per-unit-fr','expected-efn-fulfilment-fee-per-unit-uk']
RAW=tsv(HEADERS,[['B0TEST0003','a','IE','EUR','0.94','2.77','2.77','7.00'],['B0TEST0003','a','BE','EUR','2.16','--','2.16','2.16']])

def test_efn_report_preserves_routes_and_excludes_uk_remote_fulfilment():
 rows=reports.parse(RAW,'fees')
 assert rows[0]['fba_fee']=='0.94'
 assert rows[0]['efn_fees']=={'DE':'2.77','FR':'2.77','UK':'7.00'}
 assert reports.selected_fees(rows[0],'efn')==(['2.77','2.77'],'EFN 跨境配送预估')
 assert reports.selected_fees(rows[1],'domestic')==(['2.16'],'本地配送预估')
 assert rows[1]['efn_fees']['DE'] is None

@pytest.mark.parametrize('values',[{}, {'DE':None}, {'UK':'2.77'}])
def test_missing_efn_never_falls_back_to_domestic_or_zero(values):
 item={'fba_fee':'0.94','market':'IE','efn_fees':values}
 assert reports.selected_fees(item,'efn')==([],'EFN 费用待更新')


def test_efn_zero_is_valid_but_invalid_fee_does_not_replace_snapshot():
 row=reports.parse(RAW.replace('2.77','0'),'fees')[0]
 assert reports.selected_fees(row,'efn')[0]==['0','0']
 for bad in ('NaN','-2.77','invalid'):
  with pytest.raises(reports.AmazonError):reports.parse(RAW.replace('2.77',bad),'fees')


def test_policy_scoped_by_store_market_and_range_retained(monkeypatch):
 monkeypatch.setattr(settings,'LOCAL',{'fba_fee_modes':{'DemoStoreA':{'IE':'efn'}}})
 monkeypatch.setattr(metrics,'now',lambda:AT)
 pk=seed(payload())
 with Session.begin() as db:
  listing=db.get(models.Listing,pk);listing.marketplace='IE'
  db.add(reports.FeeReport(store='DemoStoreA',kind='fees',rows=reports.parse(RAW.replace('2.77\t2.77','2.77\t2.99'),'fees'),synced_at=AT,status='succeeded'))
 with Session() as db:
  out=[{}];metrics.enrich(db,[db.get(models.Listing,pk)],out)
 assert out[0]['fees']['fba'][0]['min']=='2.77'
 assert out[0]['fees']['fba'][0]['max']=='2.99'
 assert out[0]['fees']['fba'][0]['basis']=='EFN 跨境配送预估'
 assert reports.fee_mode('DemoStoreB','IE')=='efn'
 assert reports.fee_mode('DemoStoreA','BE')=='domestic'
 # Existing snapshots lack EFN fields: hide the inapplicable domestic amount.
 with Session.begin() as db:
  report=db.get(reports.FeeReport,('DemoStoreA','fees'))
  report.rows=[{k:v for k,v in row.items() if k!='efn_fees'} for row in report.rows]
 with Session() as db:
  out=[{}];metrics.enrich(db,[db.get(models.Listing,pk)],out)
 assert out[0]['fees']['fba'][0]['min'] is None
 assert out[0]['fees']['fba'][0]['basis']=='EFN 费用待更新'


def snapshot(monkeypatch):
 rows=reports.parse(RAW,'fees')
 with Session.begin() as db:db.add(reports.FeeReport(store='DemoStoreA',kind='fees',rows=rows,report_id='saved',synced_at=AT,status='succeeded',error=None))
 status=Mock(return_value={'processingStatus':'DONE','reportDocumentId':'document'})
 download=Mock(return_value=RAW)
 monkeypatch.setattr(refresh_fee_report.transport,'status',status)
 monkeypatch.setattr(refresh_fee_report.transport,'download',download)
 return status,download


def test_refresh_only_reparses_existing_report_and_retains_source_time(monkeypatch):
 status,download=snapshot(monkeypatch)
 result=refresh_fee_report.refresh('DemoStoreA','IE','efn')
 assert result=={'rows':1,'with_fees':1,'pending':0}
 status.assert_called_once_with('DemoStoreA','saved')
 download.assert_called_once_with('DemoStoreA','document')
 with Session() as db:
  row=db.get(reports.FeeReport,('DemoStoreA','fees'))
  assert row.synced_at==AT and row.status=='succeeded' and row.report_id=='saved'
  assert row.rows[0]['efn_fees']['DE']=='2.77'


def test_refresh_refuses_to_overwrite_concurrent_sync(monkeypatch):
 _,download=snapshot(monkeypatch)
 def concurrent(*args):
  with Session.begin() as db:db.get(reports.FeeReport,('DemoStoreA','fees')).report_id='new-report'
  return RAW
 download.side_effect=concurrent
 with pytest.raises(ValueError,match='同步期间'):refresh_fee_report.refresh('DemoStoreA','IE','efn')
 with Session() as db:assert db.get(reports.FeeReport,('DemoStoreA','fees')).report_id=='new-report'


def test_refresh_missing_efn_does_not_change_snapshot(monkeypatch):
 _,download=snapshot(monkeypatch);download.return_value=RAW.replace('2.77','--')
 with pytest.raises(ValueError,match='未提供'):refresh_fee_report.refresh('DemoStoreA','IE','efn')
 with Session() as db:assert db.get(reports.FeeReport,('DemoStoreA','fees')).rows[0]['efn_fees']['DE']=='2.77'


def test_config_preserves_other_settings_and_private_rollback_copy(tmp_path,monkeypatch):
 monkeypatch.setattr(refresh_fee_report,'ROOT',tmp_path)
 config=tmp_path/'config';config.mkdir();path=config/'local.json'
 original={'unrelated':{'value':'keep'},'fba_fee_modes':{'DemoStoreB':{'IE':'domestic'}}}
 path.write_text(__import__('json').dumps(original))
 refresh_fee_report.configure('DemoStoreA','IE','efn')
 data=__import__('json').loads(path.read_text())
 assert data['unrelated']==original['unrelated']
 assert data['fba_fee_modes']=={'DemoStoreA':{'IE':'efn'},'DemoStoreB':{'IE':'domestic'}}
 assert path.stat().st_mode & 0o777==0o600
 assert __import__('json').loads((tmp_path/'backups/fba-fee-config-before.json').read_text())==original


@pytest.mark.parametrize('legacy',[{}, {'fba_fee_modes':{'DemoStoreA':{'IE':'domestic','BE':'efn'}}}])
def test_ireland_efn_applies_to_all_accounts_including_new_and_legacy(monkeypatch,legacy):
 monkeypatch.setattr(settings,'LOCAL',legacy)
 for store in ('DemoStoreA','DemoStoreB','NewAccount'):
  assert reports.fee_mode(store,'IE')=='efn'
 assert reports.fee_mode('DemoStoreB','BE')=='domestic'
 assert reports.fee_mode('DemoStoreA','UK')=='domestic'
 if legacy:assert reports.fee_mode('DemoStoreA','BE')=='efn'
