"""Stateless MCP JSON transport and a small, authenticated ERP tool allowlist."""
import json,re
import httpx
from fastapi import APIRouter,Request,HTTPException
from fastapi.responses import JSONResponse,Response
from fastapi.encoders import jsonable_encoder
from .auth import principal
from .permissions import can
from .listing_editor import FIELDS
from .integration_products import TOOLS as PRODUCT_TOOLS, DESTRUCTIVE
from .integration_advertising import TOOLS as ADVERTISING_TOOLS, router as advertising_query_router
from .integration_documents import TOOLS as DOCUMENT_TOOLS
from .integration_planning import TOOLS as PLANNING_TOOLS, DESTRUCTIVE as PLANNING_DESTRUCTIVE
from .integration_pricing import TOOLS as PRICING_TOOLS, DESTRUCTIVE as PRICING_DESTRUCTIVE
from .integration_logistics import TOOLS as LOGISTICS_TOOLS, DESTRUCTIVE as LOGISTICS_DESTRUCTIVE
from .integration_warehouse import TOOLS as WAREHOUSE_TOOLS, DESTRUCTIVE as WAREHOUSE_DESTRUCTIVE
DESTRUCTIVE=DESTRUCTIVE|PLANNING_DESTRUCTIVE|PRICING_DESTRUCTIVE|LOGISTICS_DESTRUCTIVE|WAREHOUSE_DESTRUCTIVE
from .integration_listing import TOOLS as LISTING_TOOLS, DESTRUCTIVE as LISTING_DESTRUCTIVE, router as listing_router
DESTRUCTIVE=DESTRUCTIVE|LISTING_DESTRUCTIVE
from .integration_document_tags import TOOLS as TAG_TOOLS,packing_router
from .document_tags import router as tags_router
router=APIRouter()
router.include_router(tags_router)
router.include_router(packing_router)
router.include_router(listing_router)
from .integration_settlements import TOOLS as SETTLEMENT_TOOLS,DESTRUCTIVE as SETTLEMENT_DESTRUCTIVE,router as settlement_router
DESTRUCTIVE=DESTRUCTIVE|SETTLEMENT_DESTRUCTIVE
from .logistics_audit import router as logistics_audit_router
router.include_router(logistics_audit_router)
router.include_router(settlement_router)
router.include_router(advertising_query_router)

def obj(properties,required=()):return {'type':'object','properties':properties,'required':list(required),'additionalProperties':False}
S={'type':'string'}
PAGE={'type':'integer','minimum':1}
ID={'type':'integer','minimum':1}
QUERY=obj({'q':S,'store':S,'marketplace':S,'page':PAGE,'page_size':{'type':'integer','minimum':1,'maximum':100}})
TOOLS=TAG_TOOLS+[
 ('listings_query','查询 Listing（按用户授权店铺）；inventory.transfer 为待调仓数量（亚马逊仓间调拨），独立于 processing 入库中，null 表示尚未获取；listing_status 为中文状态（在售/停售/已删除/缺货/未知），listing_status_detail 提供判断依据和时间，仅 can_update=true 时可据此更新外部表格，false 应保留原状态。不可购买不等于缺货或删除；目前无删除通知接入，无明确 DELETED 证据时不判已删除。','listing','view','GET','/api/listings',QUERY),
 ('listing_detail','查看 Listing 的最新本地 version 与完整 edit_fields，支持当前产品类型模板中所有 editable=true 的属性，不以固定字段名单限制；schema 为填写结构，名称中文、选项保留站点语言。attributes 为卖家原值，reference 为目录参考值；inventory.transfer 为待调仓数量，null 表示尚未获取；listing_status 为中文状态（在售/停售/已删除/缺货/未知），listing_status_detail 提供判断依据和时间，仅 can_update=true 时可据此更新外部表格，false 应保留原状态。不可购买不等于缺货或删除；目前无删除通知接入，无明确 DELETED 证据时不判已删除。','listing','view','GET','/api/listings/{id}',obj({'id':ID},['id'])),
 ('listing_verify','核对已提交的 Listing 修改','listing','operate','POST','/api/listings/{id}/submissions/{submission_id}/verify',obj({'id':ID,'submission_id':{'type':'string','format':'uuid'}},['id','submission_id'])),
 ('shipments_query','查询 FBA 货件列表，支持货件号精确筛选、SKU/货件名称搜索、店铺、站点、状态、发货日期、未接收及异常筛选。返回目的仓、发货/接收/未接收数量、物流信息和 SKU 预览。','fba.list','view','GET','/api/fba/shipments',obj({**QUERY['properties'],'shipment_id':S,'status':S,'dispatch_start':{'type':'string','format':'date'},'dispatch_end':{'type':'string','format':'date'},'remaining_only':{'type':'boolean'},'anomaly_only':{'type':'boolean'},'logistics_pending':{'type':'boolean'}})),
 ('shipment_detail','按货件列表返回的数字 id 查询货件详情，包含状态、目的国/仓库、日期、发货/接收/未接收数量、物流跟踪信息、完整 SKU/FNSKU 明细和历史快照','fba.list','view','GET','/api/fba/shipments/{id}',obj({'id':ID},['id'])),
 ('orders_query','查询订单，支持时间与状态筛选','orders','view','GET','/api/orders',obj({**QUERY['properties'],'start':{'type':'string','format':'date'},'end':{'type':'string','format':'date'},'status':S})),
 ('order_detail','查询订单详情','orders','view','GET','/api/orders/{id}',obj({'id':ID},['id'])),
 ('inventory_query','查询授权本地仓库可用、锁定和待到货库存','warehouse','view','GET','/api/warehouse/stock',obj({'q':S,'warehouse_id':ID,'merge':{'type':'boolean'},'hide_zero':{'type':'boolean'},'page':PAGE,'page_size':{'type':'integer','minimum':1,'maximum':100}})),
 ('fba_inventory_query','查询 Listing 中的 FBA 库存，按授权店铺限制。inventory 中 available=可售、receiving=接收中、transfer=待调仓（亚马逊仓间调拨）、processing=入库中、shipped=在途；null 表示尚未获取，0 表示已确认零库存；listing_status 为中文状态（在售/停售/已删除/缺货/未知），listing_status_detail 提供判断依据和时间，仅 can_update=true 时可据此更新外部表格，false 应保留原状态。不可购买不等于缺货或删除；目前无删除通知接入，无明确 DELETED 证据时不判已删除。','listing','view','GET','/api/listings',QUERY)]
TOOLS.extend(LISTING_TOOLS)
TOOLS.extend(PRODUCT_TOOLS)
TOOLS.extend(PLANNING_TOOLS)
TOOLS.extend(DOCUMENT_TOOLS)
TOOLS.extend(ADVERTISING_TOOLS)
TOOLS.extend(PRICING_TOOLS)
TOOLS.extend(LOGISTICS_TOOLS)
TOOLS.extend(SETTLEMENT_TOOLS)
TOOLS.extend(WAREHOUSE_TOOLS)
from . import integration_enterprise as enterprise
router.include_router(enterprise.router)
TOOLS.extend(enterprise.TOOLS)
from .integration_packing import TOOLS as PACKING_TOOLS,router as packing_remove_router
TOOLS.extend(PACKING_TOOLS)
DESTRUCTIVE=DESTRUCTIVE|{'shipping_packing_delete'}
router.include_router(packing_remove_router)
from .mcp_features import router as features_router,enabled_names
router.include_router(features_router)
def tool_allowed(p,key,action):
 if key in enterprise.KEYS.values():return enterprise.allowed(p,key)
 return any(can(p,k,action) for k in (key if isinstance(key,tuple) else (key,)))

@router.get('/api/integration/capabilities')
def capabilities():
 p=principal.get();enabled=enabled_names()
 return {'token_expires_days':90,'listing_field_labels':FIELDS,'listing_fields':{'source':'listing_detail.edit_fields','scope':'all_template_editable','submission':'listing_update','log_query':'listing_execution_get','readback':'listing_execution_verify'},'tools':[{'name':n,'description':d,'method':m,'path':path,'inputSchema':schema} for n,d,key,a,m,path,schema in TOOLS if n in enabled and tool_allowed(p,key,a)]}
@router.get('/mcp')
def no_stream():return Response(status_code=405,headers={'Allow':'POST'})
@router.post('/mcp')
async def mcp(request:Request):
 from . import integration_audit
 try:message=await request.json()
 except Exception:message={}
 audit_id=integration_audit.begin(principal.get(),message,TOOLS)
 result=None
 try:
  result=await dispatch(request)
  return result
 finally:
  integration_audit.finish(audit_id,result)

async def dispatch(request:Request):
 # Browser callers must share the host; external MCP clients normally omit Origin.
 origin=request.headers.get('origin')
 if origin:
  from urllib.parse import urlsplit
  if urlsplit(origin).netloc!=request.headers.get('host'):raise HTTPException(403,'Origin 不允许')
 try:msg=await request.json()
 except Exception:return JSONResponse({'jsonrpc':'2.0','id':None,'error':{'code':-32700,'message':'Invalid JSON'}},status_code=400)
 if not isinstance(msg,dict) or msg.get('jsonrpc')!='2.0' or not isinstance(msg.get('method'),str):
  return JSONResponse({'jsonrpc':'2.0','id':None,'error':{'code':-32600,'message':'Invalid Request'}},status_code=400)
 if 'id' not in msg:return Response(status_code=202)
 def response(result):return JSONResponse(jsonable_encoder({'jsonrpc':'2.0','id':msg['id'],'result':result}))
 def error(code,message):return JSONResponse({'jsonrpc':'2.0','id':msg['id'],'error':{'code':code,'message':message}})
 method=msg['method'];params=msg.get('params') or {}
 if not isinstance(params,dict):return error(-32602,'Invalid params')
 if method=='initialize':return response({'protocolVersion':params.get('protocolVersion') if params.get('protocolVersion') in ('2025-03-26','2025-06-18','2025-11-25') else '2025-03-26','capabilities':{'tools':{}},'serverInfo':{'name':'amazon-erp','version':'1.0'}})
 if method=='ping':return response({})
 enabled=enabled_names()
 available=[t for t in TOOLS if t[0] in enabled and tool_allowed(principal.get(),t[2],t[3])]
 if method=='tools/list':return response({'tools':[{'name':n,'description':d,'inputSchema':schema,'annotations':{'readOnlyHint':a=='view','destructiveHint':n=='listing_submit' or n in DESTRUCTIVE}} for n,d,key,a,m,path,schema in available]})
 if method!='tools/call':return error(-32601,'Method not found')
 tool=next((t for t in available if t[0]==params.get('name')),None)
 if not tool:
  closed=next((t for t in TOOLS if t[0]==params.get('name') and t[0] not in enabled and tool_allowed(principal.get(),t[2],t[3])),None)
  return error(-32602,'此 MCP 功能已在设置中关闭' if closed else '工具不存在或没有权限')
 n,d,key,a,m,path,schema=tool;args=params.get('arguments',{})
 try:
  from jsonschema import validate,FormatChecker
  validate(args,schema,format_checker=FormatChecker())
 except Exception:return error(-32602,'工具参数格式错误，请按 inputSchema 填写')
 args=dict(args)
 if '{id}' in path:path=path.replace('{id}',str(args.pop('id')))
 if '{code}' in path:
  from urllib.parse import quote
  path=path.replace('{code}',quote(args.pop('code'),safe=''))
 if '{log_id}' in path:path=path.replace('{log_id}',args.pop('log_id'))
 if '{submission_id}' in path:path=path.replace('{submission_id}',args.pop('submission_id'))
 # Re-enter the normal API guard: expiry, revocation, grants, store isolation and
 # persistent mutation audits are identical for REST and MCP requests.
 async with httpx.AsyncClient(transport=httpx.ASGITransport(app=request.app),base_url='http://127.0.0.1',timeout=120) as client:
  scope=enterprise.dispatch_path.set(path if tool in enterprise.TOOLS else None)
  try:
   r=await client.request(m,path,headers={'Authorization':request.headers['authorization']},params=args if m=='GET' else None,json=args.get('body',{}) if m=='POST' else None)
  finally:
   enterprise.dispatch_path.reset(scope)
 try:data=r.json()
 except Exception:data={'detail':'接口返回异常'}
 return response({'content':[{'type':'text','text':json.dumps(data,ensure_ascii=False)}],'isError':r.status_code>=400})
