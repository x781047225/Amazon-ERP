"""MCP creation and receipts for local freight settlements."""
from .integration_products import obj,args,body_schema,S,ID,PAGE
from .logistics_settlement_commands import SettlementCreate,SettlementUpdate,SettlementConfirm,SettlementDelete,router
KEY='logistics.settlements'
TOOLS=[
 ('logistics_settlement_context','读取指定店铺和 FBA 货件的装箱重量、箱数、物流渠道及费用币种，并检查是否已有结算。新增前核对渠道、费用和币种；没有同步的数据不要猜测。仅查询 ERP 本地数据。',KEY,'view','GET','/api/logistics/settlements/context',obj({'store':S,'shipment_id':S},['store','shipment_id'])),
 ('logistics_settlements_query','分页查询授权店铺的物流结算记录，q 支持 FBA 号或货代名称；返回状态、费用、总价及 revision。',KEY,'view','GET','/api/logistics/settlements',obj({'q':S,**PAGE})),
 ('logistics_settlement_detail','按结算记录 id 查询当前费用、总价及结算状态，仅授权店铺可见。',KEY,'view','GET','/api/logistics/settlements/{id}',args(identified=True)),
 ('logistics_settlement_create','直接新增物流结算记录，不需要预览。boxes 可补录非负整数箱数，省略或 null 自动取货件装箱数据；仅修改结算记录，不改原装箱单。历史录入可传 history.created_at（含时区），自动标记历史，省略则普通新增。仅新增未结算记录，不执行确认结算或亚马逊写入。request_id 使用 UUID，同一次请求重试复用相同编号和全部参数，不重复新增。费用使用渠道币种：duty_fee 为 Duty 关税金额（默认0、非负），extra_product_name_fee 为超品名费（默认0、非负），miscellaneous 为其他费用（可为负数，抵扣合计）；computed_total=装箱重量×单价+附加费+清关费+报关费+Duty关税+超品名费+其他费用，total_override 留空采用计算值。返回 settlement_id、log_id 及真实执行结果。结构合法且已授权请求的业务失败也保留日志；同店铺同货件已有结算则拒绝新增。',KEY,'operate','POST','/api/logistics/settlements/actions/create',args(body_schema(SettlementCreate))),
 ('logistics_settlement_log','按新增、修改、确认结算或删除接口返回的 log_id 查询持久化执行日志，传入 id=log_id。返回操作人、时间、来源、费用请求、成功时保存的记录快照或失败原因；日志代表当次执行结果，当前记录请用 logistics_settlement_detail 查询。不重复执行，仅授权店铺可见。',KEY,'view','GET','/api/logistics/settlements/logs/{id}',args(identified=True)),
 ('logistics_settlement_update','修改物流结算记录，boxes 可补录或修正为非负整数箱数，省略或 null 保留原值；保留修改前后箱数、操作人和时间，不改原装箱单。先查询详情，提供当前 revision、完整费用字段及 request_id UUID。相同请求重试不重复修改。已结算记录按实际收费重量重新计算总价并保留结算人和时间，未结算记录不会自动确认结算。返回 log_id 及真实结果。',KEY,'operate','POST','/api/logistics/settlements/{id}/edit',args(body_schema(SettlementUpdate),True)),
 ('logistics_settlement_confirm','确认 ERP 本地物流结算。先查询详情并核对费用，传结算 id、店铺、当前 revision 和 request_id UUID。可传大于零的实际收费重量 kg，省略则使用已保存的实际收费重量。按实际收费重量和已保存费用计算总价，记录结算人和时间并返回 log_id；不会付款或提交亚马逊。相同请求重试返回原执行结果。',KEY,'operate','POST','/api/logistics/settlements/{id}/confirm',args(body_schema(SettlementConfirm),True)),
 ('logistics_settlement_delete','删除指定物流结算记录，须传授权店铺 store、当前 revision 和 request_id UUID。删除后不再计入结算/财务汇总，历史日志和删除前快照保留。相同请求重试不重复执行；返回 log_id 及结果。',KEY,'operate','POST','/api/logistics/settlements/{id}/delete',args(body_schema(SettlementDelete),True)),
 ('logistics_settlement_logs','分页查询物流结算的页面及 MCP 操作日志；可用 entity_id 筛选记录，删除后的日志仍可查。返回操作人、时间、来源和修改前后值，仅授权店铺可见。',KEY,'view','GET','/api/logistics/settlements/audit/logs',obj({'entity_id':ID,'log_id':ID,**PAGE})),
]
TOKEN_ROUTES={(m,p.replace('{id}',r'[1-9][0-9]*')) for _,_,_,_,m,p,_ in TOOLS}

DESTRUCTIVE={'logistics_settlement_update','logistics_settlement_confirm','logistics_settlement_delete'}
