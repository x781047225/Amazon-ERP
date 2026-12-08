"""Only history-label read/write capabilities; ordinary creates remain unchanged."""
from .integration_products import obj,body_schema,S
from .document_tags import HistoryUpdate,KINDS
TOOLS=[]
NAMES={'purchase_plan':'采购计划','purchase_order':'采购单','shipping_plan':'发货计划','packing_list':'装箱单','settlement':'结算单'}
for kind,permission in KINDS.items():
 identity='采购计划批次号' if kind=='purchase_plan' else '采购单任一商品行 id（整张采购单共享标签）' if kind=='purchase_order' else '装箱单记录 id（shipping_plan_detail 的 packing_id 或 packing_history.id，不是发货计划 id）' if kind=='packing_list' else '单据 id'
 TOOLS.append((kind+'_history_query','读取'+NAMES[kind]+'的历史标签。keys 为逗号分隔的'+identity+'，最多100个。未标记返回 historical=false、tags=[]、revision=0。',permission,'view','GET','/api/document-tags/'+kind,obj({'keys':S},['keys'])))
 TOOLS.append((kind+'_history_set','设置'+NAMES[kind]+'的历史标签。code 传'+identity+'；先读取标签获取 revision。同步历史数据后设 historical=true；移除标签设 false。正常新增（包括AI新增）不要调用，不会自动继承来源单据标签。仅改历史标记，不改变业务状态、金额、库存或结算。',permission,'operate','POST','/api/document-tags/'+kind+'/{code}',obj({'code':{**S,'pattern':'^[A-Za-z0-9_-]{1,100}$'},'body':body_schema(HistoryUpdate)},['code','body'])))
TOKEN_ROUTES={(m,p.replace('{code}',r'[A-Za-z0-9_-]{1,100}')) for _,_,_,_,m,p,_ in TOOLS}
