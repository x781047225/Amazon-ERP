"""Reparse an existing fee report; never create reports or modify Amazon data.

Run after deploying code, before restarting API/workers:
  python -m app.refresh_fee_report --store SHOP --market IE --mode efn
"""
import argparse
import json
import os
from . import models  # Register models before importing fee_reports.
from .db import Session
from .fee_reports import FeeReport,parse,selected_fees
from . import report_transport as transport
from .settings import ROOT,MARKETS


def refresh(store,market,mode):
 if market not in MARKETS or mode not in ('domestic','efn'):raise ValueError('Invalid fee policy')
 with Session() as db:
  snapshot=db.get(FeeReport,(store,'fees'))
  if not snapshot or not snapshot.report_id or snapshot.status!='succeeded':raise ValueError('没有已成功同步的费用报告，请先完成商品费用报告同步')
  report_id=snapshot.report_id;previous_at=snapshot.synced_at;previous_rows=snapshot.rows
 meta=transport.status(store,report_id)
 if meta.get('processingStatus')!='DONE' or not meta.get('reportDocumentId'):
  raise ValueError('费用报告尚未完成，保留现有数据与配送设置')
 rows=parse(transport.download(store,meta['reportDocumentId']),'fees')
 candidates=[row for row in rows if row['market']==market]
 available=sum(bool(selected_fees(row,mode)[0]) for row in candidates)
 if not available:raise ValueError('报告未提供所选配送方式的费用，保留现有数据与配送设置')
 # Check that a concurrent sync did not replace this snapshot during download.
 with Session.begin() as db:
  snapshot=db.get(FeeReport,(store,'fees'),with_for_update=True)
  if not snapshot or snapshot.report_id!=report_id or snapshot.synced_at!=previous_at or snapshot.rows!=previous_rows:
   raise ValueError('报告同步期间发生更新，请重试；未覆盖新快照')
  snapshot.rows=rows
  # A reparse is not a fresh Amazon report: retain status, errors and source time.
 return {'rows':len(candidates),'with_fees':available,'pending':len(candidates)-available}


def configure(store,market,mode):
 path=ROOT/'config/local.json'
 original=path.read_text();config=json.loads(original)
 modes=config.setdefault('fba_fee_modes',{})
 modes.setdefault(store,{})[market]=mode
 # Keep a private rollback copy without displaying/uploading configuration.
 backup=ROOT/'backups/fba-fee-config-before.json'
 backup.parent.mkdir(parents=True,exist_ok=True)
 if not backup.exists():
  fd=os.open(backup,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
  with os.fdopen(fd,'w') as file:file.write(original)
 temporary=path.with_suffix('.fee-mode.tmp')
 fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 try:
  with os.fdopen(fd,'w') as file:json.dump(config,file,ensure_ascii=False,indent=2);file.write('\n')
  if path.read_text()!=original:raise ValueError('运行配置已被其他操作更新，请重试')
  temporary.replace(path)
 finally:
  temporary.unlink(missing_ok=True)


def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument('--store',required=True)
 parser.add_argument('--market',required=True,choices=MARKETS)
 parser.add_argument('--mode',required=True,choices=('efn','domestic'))
 args=parser.parse_args()
 result=refresh(args.store,args.market,args.mode)
 configure(args.store,args.market,args.mode)
 print(json.dumps(result,ensure_ascii=False))
 print('费用报告已重读，配送设置已保存；请重启 API 和任务进程使设置生效。')

if __name__=='__main__':main()
