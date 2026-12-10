"""Persistent global MCP gates; account permissions remain an independent requirement."""
import re
from fastapi import APIRouter,HTTPException
from pydantic import BaseModel,ConfigDict,Field,StrictBool
from sqlalchemy import select,text
from .db import Session
from .models import AccessAudit
from .auth import principal

router=APIRouter(prefix='/api/settings/mcp-functions')
ACTION='mcp_features_update'

def catalog():
 from .integration import TOOLS
 from .permissions import MENU
 groups={}
 for name,description,key,action,method,path,_ in TOOLS:
  signature=(method,path)
  if signature not in groups:
   k=key[0] if isinstance(key,tuple) else key
   parts=k.split('.');menu,tabs=MENU.get(parts[0],(parts[0],{}))
   groups[signature]={'id':name,'name':re.split('[。；，]',description)[0],'module':menu+(' / '+tabs.get(parts[1],parts[1]) if len(parts)>1 else ''),'action':'查询' if action=='view' else '操作','description':description,'tools':[],'method':method,'path':path}
  groups[signature]['tools'].append(name)
 return list(groups.values())

def latest(db):return db.scalar(select(AccessAudit).where(AccessAudit.action==ACTION,AccessAudit.target=='global').order_by(AccessAudit.id.desc()).limit(1))
def state(db):
 row=latest(db)
 return (row.id if row else 0,dict((row.detail or {}).get('overrides',{})) if row else {})
def enabled_names():
 with Session() as db:_,overrides=state(db)
 return {name for group in catalog() if all(overrides.get(n,True) for n in group['tools']) for name in group['tools']}

def route_matches(template,path):
 pattern=''.join('[^/]+' if part.startswith('{') else re.escape(part) for part in re.split(r'(\{[^}]+\})',template))
 return re.fullmatch(pattern,path) is not None

def enforce_token_route(method,path):
 if path=='/api/integration/capabilities':return
 groups=[g for g in catalog() if g['method']==method and route_matches(g['path'],path)]
 # Old Listing REST helpers are governed by the Listing write gate as well.
 if not groups and method=='POST' and re.fullmatch(r'/api/listings/\d+/(preview|submit)',path):
  groups=[g for g in catalog() if 'listing_update' in g['tools']]
 if not groups:raise HTTPException(403,'此接口未列入 MCP 功能清单')
 enabled=enabled_names()
 if not any(g['id'] in enabled for g in groups):raise HTTPException(403,'此 MCP 功能已在设置中关闭')

def admin_only():
 p=principal.get() or {}
 if not p.get('is_admin') or p.get('token_id'):raise HTTPException(403,'仅 ERP 管理员可在设置中管理 MCP 功能')

def response(db):
 revision,overrides=state(db)
 return {'revision':revision,'rows':[{**g,'enabled':all(overrides.get(n,True) for n in g['tools'])} for g in catalog()]}

@router.get('')
def read():
 admin_only()
 with Session() as db:return response(db)

class Update(BaseModel):
 model_config=ConfigDict(extra='forbid')
 revision:int=Field(ge=0)
 changes:dict[str,StrictBool]=Field(min_length=1,max_length=1000)

@router.post('')
def update(body:Update):
 admin_only()
 groups=catalog();by_name={n:g for g in groups for n in g['tools']}
 if any(n not in by_name for n in body.changes):raise HTTPException(422,'包含未知 MCP 功能')
 expanded={}
 for name,value in body.changes.items():
  for alias in by_name[name]['tools']:
   if alias in expanded and expanded[alias]!=value:raise HTTPException(422,'同一接口的关联功能开关不能冲突')
   expanded[alias]=value
 with Session.begin() as db:
  db.execute(text("SELECT pg_advisory_xact_lock(hashtext('mcp-features'))"))
  revision,overrides=state(db)
  if revision!=body.revision:raise HTTPException(409,'MCP 功能设置已被修改，请刷新后重试')
  changes=[{'tool':n,'before':overrides.get(n,True),'after':v} for n,v in expanded.items() if overrides.get(n,True)!=v]
  if changes:
   overrides.update(expanded)
   db.add(AccessAudit(actor=principal.get()['username'],action=ACTION,target='global',detail={'overrides':overrides,'changes':changes,'source':'web'}));db.flush()
  return response(db)
