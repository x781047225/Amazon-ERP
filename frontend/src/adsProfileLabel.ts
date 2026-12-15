export const accountTypes:Record<string,string>={seller:'Seller（卖家）',vendor:'Vendor（供应商）',unknown:'未知类型'}

export function adsProfileLabel(p?:{id:string,account:string,country:string,account_type?:string}){
  if(!p)return '请选择广告账户'
  const type=p.account_type||'unknown'
  return [p.account,p.country==='GB'?'UK':p.country,accountTypes[type]||type,'尾号 '+String(p.id).slice(-4)].join(' · ')
}
