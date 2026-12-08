const fields=new Set(['placementTop','placementRest','placementProduct','placementBusiness'])
export function placementChange(row,value){
 if(!fields.has(row?.placement_field))throw new Error('无法识别此广告位，请刷新后重试')
 const percent=Number(value)
 if(value==null||String(value).trim()===''||!Number.isInteger(percent)||percent<0||percent>900)throw new Error('竞价调整须为 0 至 900 的整数')
 if(percent===Number(row.adjustment))throw new Error('竞价调整没有变化')
 return {[row.placement_field]:percent}
}
