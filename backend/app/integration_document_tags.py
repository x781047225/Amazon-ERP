"""Historical labels, original business timestamps and structured packing import."""
from .integration_products import obj,body_schema,S,PAGE,args
from .history_packing import HistoricalPacking,HistoricalRepacking,router as packing_router
from .document_tags import HistoryUpdate,KINDS
TOOLS=[]
NAMES={'purchase_plan':'采购计划','purchase_order':'采购单','shipping_plan':'发货计划','packing_list':'装箱单','settlement':'结算单'}
for kind,permission in KINDS.items():
 identity='采购计划批次号' if kind=='purchase_plan' else '采购单商品明细行 id（标签整单共享，created_at/arrived_at 只读取或修改该 id 明细，不修改同单其他商品）' if kind=='purchase_order' else '装箱单记录 id（shipping_plan_detail 的 packing_id 或 packing_history.id，不是发货计划 id）' if kind=='packing_list' else '单据 id'
 TOOLS.append((kind+'_history_query','读取'+NAMES[kind]+'的历史标签。keys 为逗号分隔的'+identity+'，最多100个。未标记返回 historical=false、tags=[]、revision=0。',permission,'view','GET','/api/document-tags/'+kind,obj({'keys':S},['keys'])))
 TOOLS.append((kind+'_history_set','设置'+NAMES[kind]+'的历史标签。code 传'+identity+'；先读取标签获取 revision。同步历史数据时设 historical=true；可同时传 created_at 原创建时间、采购单 arrived_at 原实际到货时间、发货计划 planned_ship_date 计划发货日期 / shipped_at 实际发货时间 / fba_shipment_id。时间需含时区，没有近期日期限制；省略的字段保持原值。修改时间仍保留真实审计时间。移除标签设 false。正常新增（包括AI新增）不要调用，不会自动继承来源单据标签。标签及原时间补录不改变数量、库存或结算状态。到货数量仍通过到货接口登记。',permission,'operate','POST','/api/document-tags/'+kind+'/{code}',obj({'code':{**S,'pattern':'^[A-Za-z0-9_-]{1,100}$'},'body':body_schema(HistoryUpdate)},['code','body'])))
 TOOLS.append((kind+'_history_logs','查看历史标签及原时间补录的真实操作日志；时间字段为当次 ERP 操作时间，detail.business_times 是原业务时间。',permission,'view','GET','/api/document-tags/'+kind+'/{code}/logs',obj({'code':{**S,'pattern':'^[A-Za-z0-9_-]{1,100}$'},**PAGE},['code'])))
TOOLS.append(('historical_packing_create','按店铺及 FBA 号为历史发货计划录入装箱单，无需上传 Excel。先用 shipping_plan_create 的 history.fba_shipment_id 关联 FBA 号（lock_inventory=false），读取计划 revision，再传 boxes（最多400箱，每箱最多400条SKU明细）箱规和 SKU 数量、created_at 原装箱时间及唯一 request_id。自动标记历史并保留可下载 Excel。原请求重试不重复；不锁定或扣减库存，不创建 STA 或调用亚马逊。已有装箱单拒绝覆盖；后续时间修正用 packing_list_history_set。','shipping','operate','POST','/api/shipping/history-packing',args(body_schema(HistoricalPacking))))
TOOLS.append(('historical_packing_repack','修正已导入的历史发货计划装箱记录。先读 shipping_plan_detail，传 plan_id、plan_revision、当前 packing_id、唯一 request_id、reason 和完整 boxes（不是增量，最多400箱，每箱最多400条SKU明细）。可改分箱、数量、重量及尺寸；SKU 必须属于原计划，装箱总数不得超过计划数量。created_at/note 省略保留原值。原子替换当前装箱单，旧文件和修正日志永久保留；重复请求不重复创建。仅限无库存锁定、无真实出库、无有效 STA 的历史计划，不改计划商品或数量，不操作库存、货件、费用或亚马逊。','shipping','operate','POST','/api/shipping/history-packing/replace',args(body_schema(HistoricalRepacking))))
TOKEN_ROUTES={(m,p.replace('{code}',r'[A-Za-z0-9_-]{1,100}')) for _,_,_,_,m,p,_ in TOOLS}
