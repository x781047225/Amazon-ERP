const servingNames={
 BUDGET_UPDATING:['预算更新中','warning'],AD_STATUS_LIVE:['投放中','success'],TARGETING_CLAUSE_STATUS_LIVE:['投放中','success'],AD_ELIGIBLE:['可投放','success'],ELIGIBLE:['可投放','success'],AD_INELIGIBLE:['不可投放','danger'],INELIGIBLE:['不可投放','danger'],OTHER:['其他状态','muted'],UNKNOWN:['未知状态','muted'],AD_CREATION_FAILED:['广告创建失败','danger'],AD_CREATION_OFFLINE_FAILED:['广告创建失败','danger'],AD_CREATION_OFFLINE_IN_PROGRESS:['广告创建中','warning'],AD_CREATION_OFFLINE_PENDING:['等待创建','warning'],PIR_RULE_EXCLUDED:['规则已排除','muted'],VARIATION_PARENT:['父体不可投放','danger'],
 OUT_OF_BUDGET:['预算不足','danger'],EXCEED_SPENDS_LIMIT:['超出花费限制','danger'],PAYMENT_FAILURE:['付款失败','danger'],PENDING_REVIEW:['待审核','warning'],PENDING_START_DATE:['未到开始日期','warning'],CREATIVE_REJECTED:['素材审核未通过','danger'],REJECTED:['审核未通过','danger'],POLICING_SUSPENDED:['投放受限','danger'],ARCHIVED:['已归档','muted'],PAUSED:['已暂停','muted'],STATUS_ENABLED:['已启用','success'],INCOMPLETE:['资料不完整','warning'],LOW_BID:['竞价过低','warning'],ENDED:['已结束','muted'],OUT_OF_STOCK:['缺货','danger'],NO_INVENTORY:['缺货','danger'],NOT_BUYABLE:['商品不可购买','danger'],NOT_IN_BUYBOX:['未获得购物车','warning'],NO_PURCHASABLE_OFFER:['没有可购买报价','danger'],MISSING_IMAGE:['缺少图片','warning'],MISSING_DECORATION:['素材不完整','warning'],LANDING_PAGE_NOT_AVAILABLE:['落地页不可用','danger'],ADS_NOT_DELIVERING:['广告未投放','warning'],BLOCKED:['投放被阻止','danger']
}
export function servingLabels(value){
 if(value==null||value==='')return []
 if(Array.isArray(value))return value.flatMap(servingLabels)
 if(typeof value==='object')return Object.values(value).flatMap(servingLabels)
 const code=String(value).replace(/_DETAIL$/,'')
 const key=servingNames[code]?code:Object.keys(servingNames).find(k=>code.endsWith('_'+k))
 const [label,tone]=key?servingNames[key]:['其他投放状态','muted']
 return [{label,tone}]
}
export function deliveryLabels(row){
 const value=row.servingStatus??row.raw_fields?.['extendedData.servingStatus']??row.raw_fields?.servingStatus
 const labels=servingLabels(value)
 return [...new Map(labels.map(item=>[item.label,item])).values()]
}
export function deliverySource(row){
 const source=row.serving_status_inherited?({'campaign':'广告活动','adgroup':'广告组'}[row.serving_status_source]||'上级'):''
 return source?'受所属'+source+'限制':''
}

// Current serving metadata takes precedence; historical report spend is not today's usage.
export function budgetAppearance(row){
 const labels=deliveryLabels(row)
 if(['PAUSED','ARCHIVED'].includes(row.state))return {tone:'muted',label:''}
 if(labels.some(s=>s.label==='预算不足'))return {tone:'danger',label:'预算不足'}
 if(labels.some(s=>s.label==='预算更新中'))return {tone:'warning',label:'更新中'}
 return {tone:labels.some(s=>s.tone==='success')?'normal':'muted',label:''}
}
export function extraDeliveryLabels(row,level){
 return deliveryLabels(row).filter(s=>level!=='campaign'||!['预算不足','预算更新中','已启用','投放中','可投放','已暂停','已归档'].includes(s.label))
}
