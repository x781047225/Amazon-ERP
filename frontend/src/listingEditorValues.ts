import type {EditorSchema} from './listingTypes'
export const cloneValue=<T>(value:T):T=>value===undefined?value:JSON.parse(JSON.stringify(value))
export const sameValue=(a:any,b:any)=>JSON.stringify(a)===JSON.stringify(b)
export function emptyValue(n:EditorSchema):any {
 if(n.type==='object'||n.properties)return Object.fromEntries(Object.entries(n.properties||{}).filter(([k,v])=>['marketplace_id','language_tag'].includes(k)||v.hidden&&v.enum?.length===1).map(([k,v])=>[k,v.default??v.enum?.[0]]).filter(([,v])=>v!==undefined))
 if(n.type==='array'||n.items)return []
 return undefined
}
// Build a leaf patch from the saved value, never from unsent sibling edits.
export function isolateInput(base:any,current:any,path:string[],schema:EditorSchema):any {
 if(!path.length)return cloneValue(current)
 const [key,...rest]=path
 if(Array.isArray(current)||Array.isArray(base)||schema.type==='array'){
  const index=Number(key),out=cloneValue(Array.isArray(base)?base:[])
  if(Array.isArray(current)&&current.length<out.length)throw new Error('此属性有条目删除，请使用“预览并提交”核对完整变更')
  if(index>out.length)throw new Error('请先提交前面的新增条目，或使用“预览并提交”一起保存')
  out[index]=isolateInput(out[index],current?.[index],rest,schema.itemSchemas?.[index]||schema.items||{})
  return out
 }
 const out=cloneValue(base&&typeof base==='object'?base:emptyValue(schema)||{})
 const next=isolateInput(out[key!],current?.[key!],rest,schema.properties?.[key!]||{})
 if(next===undefined)delete out[key!];else out[key!]=next
 return out
}
export function valueAt(value:any,path:string[]){return path.reduce((v,k)=>v?.[k],value)}
export function replaceAt(value:any,path:string[],next:any):any {
 if(!path.length)return cloneValue(next)
 const [key,...rest]=path,out=cloneValue(value)
 if(out==null)return out
 const v=replaceAt(out[key!],rest,next)
 if(v===undefined)delete out[key!];else out[key!]=v
 return out
}
export const editorLabels:Record<string,string>={parent_sku:'父 SKU',child_relationship_type:'关系类型',value:'内容',name:'名称',currency:'币种',audience:'买家类型',our_price:'日常售价',discounted_price:'促销价格',schedule:'价格及生效时间',value_with_tax:'含税价格',start_at:'开始时间',end_at:'结束时间',minimum_seller_allowed_price:'最低允许售价',maximum_seller_allowed_price:'最高允许售价',quantity_discount_plan:'企业买家数量折扣',discount_type:'折扣方式',levels:'折扣阶梯',lower_bound:'起购数量',discount_value:'折扣值',automated_pricing_merchandising_rule_plan:'自动定价规则',fulfillment_channel_code:'配送方式',quantity:'自配送数量',lead_time_to_ship_max_days:'最长备货天数',media_location:'图片地址'}

// Use native schema names verbatim; booleans without enumNames need a locale fallback.
export function nativeOptionLabel(value:any,label:string|undefined,marketplace:string):string {
 if(label)return label
 if(typeof value==='boolean'){
  const names:Record<string,[string,string]>={UK:['No','Yes'],IE:['No','Yes'],DE:['Nein','Ja'],FR:['Non','Oui'],BE:['Non','Oui'],ES:['No','Sí'],IT:['No','Sì'],NL:['Nee','Ja'],PL:['Nie','Tak'],SE:['Nej','Ja']}
  return (names[marketplace]||names.UK)![value?1:0]
 }
 return String(value)
}

export function normalizeEmptyInputs(value:any,baseline:any,schema:EditorSchema):any {
 if(sameValue(value,baseline))return cloneValue(value)
 if(typeof value==='string')return value.trim()===''?undefined:value
 if(Array.isArray(value))return value.map((item,i)=>normalizeEmptyInputs(item,baseline?.[i],schema.itemSchemas?.[i]||schema.items||{})).filter(item=>item!==undefined)
 if(value&&typeof value==='object'){
  const out:Record<string,any>={}
  for(const [key,v] of Object.entries(value)){
   const next=normalizeEmptyInputs(v,baseline?.[key],schema.properties?.[key]||{})
   if(next!==undefined)out[key]=next
  }
  // Clearing an existing primary value removes its wrapper, not just its unit/metadata.
  for(const key of ['value','value_with_tax'])if(schema.properties?.[key]&&baseline?.[key]!==undefined&&out[key]===undefined)return undefined
  if(!Object.entries(out).some(([key,v])=>!['marketplace_id','language_tag'].includes(key)&&!(Array.isArray(v)&&!v.length)))return undefined
  return out
 }
 return value
}
