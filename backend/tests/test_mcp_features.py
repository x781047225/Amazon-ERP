from fastapi.testclient import TestClient
from sqlalchemy import select
from app.main import app
from app import auth
from app.db import Session
from app.models import AccessAudit
from app.integration import TOOLS
from app.mcp_features import ACTION
from test_rbac_tokens import setup,real_auth,HEAD
from test_mcp_products import call,rpc

def admin_client(monkeypatch):
 monkeypatch.setattr(auth,'resolve_session',lambda req:{'id':999,'username':'admin','is_admin':True,'stores':['DemoStoreA'],'permissions':[]})
 return TestClient(app,headers=HEAD)

def test_all_tools_persistent_toggle_aliases_and_cached_calls(monkeypatch):
 token,_,_=setup(['listing.view','shipping.operate']);web=admin_client(monkeypatch)
 before=web.get('/api/settings/mcp-functions').json()
 assert set(n for r in before['rows'] for n in r['tools'])=={t[0] for t in TOOLS}
 assert all(r['enabled'] for r in before['rows'])
 assert 'shipping_packing_delete' in {t['name'] for t in rpc(token,'tools/list')['result']['tools']}
 r=web.post('/api/settings/mcp-functions',json={'revision':before['revision'],'changes':{'shipping_packing_delete':False,'listings_query':False}})
 assert r.status_code==200,r.text
 saved=r.json();names={t['name'] for t in rpc(token,'tools/list')['result']['tools']}
 assert 'shipping_packing_delete' not in names and 'listings_query' not in names and 'fba_inventory_query' not in names
 assert rpc(token,'tools/call',{'name':'shipping_packing_delete','arguments':{}}).get('error')
 assert token.get('/api/listings').status_code==403
 assert token.post('/api/shipping/1/packing-remove',json={}).status_code==403
 assert not any(t['name']=='listings_query' for t in token.get('/api/integration/capabilities').json()['tools'])
 reloaded=web.get('/api/settings/mcp-functions').json();assert saved==reloaded
 assert web.post('/api/settings/mcp-functions',json={'revision':before['revision'],'changes':{'listings_query':True}}).status_code==409
 enabled=web.post('/api/settings/mcp-functions',json={'revision':saved['revision'],'changes':{'listings_query':True}}).json()
 assert token.get('/api/listings').status_code==200
 assert next(r for r in enabled['rows'] if r['id']=='listings_query')['enabled']
 with Session() as db:
  log=db.scalar(select(AccessAudit).where(AccessAudit.action==ACTION).order_by(AccessAudit.id.desc()))
  assert log.actor=='admin' and log.detail['changes'] and log.created_at
 # Page routes continue independently of the MCP switch.
 assert web.get('/api/listings').status_code==200

def test_settings_are_web_admin_only_and_validate_names(monkeypatch):
 token,_,_=setup(['settings.mcp-functions.operate','users.mcp.operate'])
 assert token.get('/api/settings/mcp-functions').status_code==403
 assert token.post('/api/settings/mcp-functions',json={'revision':0,'changes':{'orders_query':False}}).status_code==403
 monkeypatch.setattr(auth,'resolve_session',lambda req:{'id':1,'username':'member','is_admin':False,'permissions':['settings.view','settings.mcp-functions.view','settings.mcp-functions.operate']})
 web=TestClient(app,headers=HEAD);assert web.get('/api/settings/mcp-functions').status_code==403
 web=admin_client(monkeypatch)
 for changes in [{'unknown':False},{'orders_query':'false'},{'listings_query':False,'fba_inventory_query':True},{}]:
  assert web.post('/api/settings/mcp-functions',json={'revision':0,'changes':changes}).status_code==422
