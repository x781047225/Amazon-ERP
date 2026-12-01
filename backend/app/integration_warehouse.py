"""MCP local warehouse tools: explicit notes, scoped access, atomic batches."""
from .integration_products import obj,args,body_schema,ID,PAGE
from .warehouse_commands import RequiredMovement,BulkMovement

LOCAL='仅操作 ERP 本地仓库，不提交亚马逊。'
RULES='kind=in 为入库（必须填写采购单价 unit_cost，每次新建批次）；kind=out 为出库（按批次先入先出，可传 lot_id 指定批次，只扣可用库存，不扣锁定数量）。每条备注 note 必填且不能全为空白。'
TOOLS=[
 ('warehouse_options','查询当前用户可访问的仓库编号、名称与管理资料。','warehouse','view','GET','/api/warehouse/options',obj({})),
 ('warehouse_movement_create','单笔入库或出库；先查询仓库及标品编号。request_id 为唯一 UUID，同请求重试不重复增减库存。'+RULES+LOCAL,'warehouse','operate','POST','/api/warehouse/movements/record',args(body_schema(RequiredMovement))),
 ('warehouse_movements_bulk','批量入库或出库，items 为 1–200 条，按输入顺序执行；全部成功或全部回滚。整批 request_id 为唯一 UUID，相同请求重试不重复增减库存，修改内容需换新编号。返回 movements 含输入 index 与流水 id。'+RULES+LOCAL,'warehouse','operate','POST','/api/warehouse/movements/bulk',args(body_schema(BulkMovement))),
 ('warehouse_movement_logs','查询指定仓库和标品的出入库流水，包括数量、成本、操作人、必填备注、时间及批次分配；可按 lot_id 筛选。','warehouse','view','GET','/api/warehouse/logs',obj({'warehouse_id':ID,'product_id':ID,'lot_id':ID,**PAGE},['warehouse_id','product_id'])),
]
TOKEN_ROUTES={(method,path) for _,_,_,_,method,path,_ in TOOLS}
DESTRUCTIVE={name for name,_,_,action,_,_,_ in TOOLS if action=='operate'}
