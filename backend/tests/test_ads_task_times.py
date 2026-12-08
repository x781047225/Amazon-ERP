from datetime import datetime,timedelta
import pytest
from app.db import Session
from app.models import AdsChange,now
from test_advertising import seed,PID,client

@pytest.mark.parametrize('kind,path,before',[
 ('search_negative','search-actions/status',{'items':[]}),
 ('bulk_edit','edit/bulk-status',{'ids':[]}),
 ('create_ad','create/status',{'direct':True,'plan':{'products':[]},'steps':[]}),
])
def test_task_status_preserves_operation_time(kind,path,before):
 seed();stamp=now()-timedelta(days=2)
 with Session.begin() as db:
  db.add(AdsChange(id='task-time',profile_id=PID,kind=kind,entity_id='',actor='test-admin',status='sending',created_at=stamp,before=before,changes={}))
 first=client.get('/api/advertising/'+path+'/task-time')
 assert first.status_code==200,first.text
 assert datetime.fromisoformat(first.json()['created_at'])==stamp
 with Session.begin() as db:
  job=db.get(AdsChange,'task-time');job.status='succeeded';job.updated_at=now()
 second=client.get('/api/advertising/'+path+'/task-time').json()
 assert second['status']=='succeeded'
 assert second['created_at']==first.json()['created_at']
