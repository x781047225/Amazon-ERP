"""Complete Listing editor MCP surface; writes execute directly and return log IDs."""
from uuid import UUID
from fastapi import APIRouter
from .listing_api import EditorState,submit_errors
from .listing_direct import DirectEdit,update,receipt,verify

router=APIRouter()
@router.post('/api/listings/{pk}/update')
def execute(pk:int,body:DirectEdit):return submit_errors(lambda:update(pk,body))
@router.get('/api/listing-executions/{log_id}')
def execution(log_id:UUID):return receipt(log_id)
@router.post('/api/listing-executions/{log_id}/verify')
def execution_verify(log_id:UUID):return submit_errors(lambda:verify(log_id))

ID={'type':'integer','minimum':1}
UUID_SCHEMA={'type':'string','format':'uuid'}
def obj(properties,required=()):return {'type':'object','properties':properties,'required':list(required),'additionalProperties':False}
def body_schema(model):return obj({'id':ID,'body':model.model_json_schema()},['id','body'])
TOOLS=[
 ('listing_update','直接执行当前产品类型模板中所有可编辑 Listing 属性的修改，无预览、无二次确认、无亚马逊预校验。调用者须有 Listing 编辑权限及店铺权限。先读取 listing_detail 的 version 和 edit_fields；changes 以属性名为键、属性对象数组为值，只填写本次获授权的属性，空数组表示删除当前站点和语言的属性。图片、尺寸、包装、合规、变体、报价及自配送数量均按模板校验，FBA 库存和只读属性不可改。request_id 使用 UUID，同请求重试必须复用该编号和全部参数，不重复执行。返回 log_id 和真实执行状态；accepted 仅代表受理，后续用 listing_execution_get 查询日志、listing_execution_verify 回读核对。','listing','operate','POST','/api/listings/{id}/update',body_schema(DirectEdit)),
 ('listing_execution_get','按 log_id 查询 Listing 编辑真实执行记录，不重新提交也不调用亚马逊。返回商品、操作人、请求属性、修改前后、状态、错误、亚马逊 submissionId 和回读时间。checking/submitting 尚未完成；failed 为发送前失败；rejected 为拒绝；accepted 为已受理未回读确认；verified 为回读一致；unknown 为结果不确定，不得换编号盲目重试。日志受当前店铺权限限制。','listing','view','GET','/api/listing-executions/{log_id}',obj({'log_id':UUID_SCHEMA},['log_id'])),
 ('listing_execution_verify','按 log_id 从亚马逊回读并更新执行日志，不重新提交修改。只核对已受理或结果不确定的执行，回读一致才标记 verified；失败或暂未传播保留真实状态和原因。','listing','operate','POST','/api/listing-executions/{log_id}/verify',obj({'log_id':UUID_SCHEMA},['log_id'])),
 ('listing_live','从亚马逊读取当前 Listing 并刷新本地缓存，不修改亚马逊。返回最新 version、完整 edit_fields 和现有值，编辑前或冲突后用于重新核对。','listing','operate','POST','/api/listings/{id}/refresh',obj({'id':ID},['id'])),
 ('listing_template_refresh','刷新当前 Listing 的产品类型模板，不修改亚马逊商品。用于缺失或过期模板，返回完整属性结构、中文名称和站点语言选项。','listing','operate','POST','/api/listings/{id}/template',obj({'id':ID},['id'])),
 ('listing_editor_resolve','按拟填写的 changes 获取条件属性和本地校验问题。只读且可选，不是执行前置步骤；不保存草稿、不预览也不调用亚马逊。','listing','view','POST','/api/listings/{id}/editor/resolve',body_schema(EditorState)),
 ('listing_variations','查询当前商品父子关系、同店铺同站点的子商品及可编辑属性。可传 sku 查找待关联商品。实际修改按各商品 id 调用 listing_update，每项独立返回执行日志。','listing','view','GET','/api/listings/{id}/variations',obj({'id':ID,'sku':{'type':'string','maxLength':200}},['id'])),
 ('listing_logs','分页查询指定商品的操作日志，包括修改字段、操作人、来源、状态和真实执行结果；不重复执行。','listing','view','GET','/api/listings/{id}/logs',obj({'id':ID,'page':{'type':'integer','minimum':1},'page_size':{'type':'integer','minimum':1,'maximum':100}},['id'])),
]
DESTRUCTIVE={'listing_update'}
TOKEN_ROUTES={('POST',r'/api/listings/\d+/update'),('GET',r'/api/listing-executions/[0-9a-f-]+'),('POST',r'/api/listing-executions/[0-9a-f-]+/verify'),('POST',r'/api/listings/\d+/refresh'),('POST',r'/api/listings/\d+/template'),('POST',r'/api/listings/\d+/editor/resolve'),('GET',r'/api/listings/\d+/variations'),('GET',r'/api/listings/\d+/logs')}
