export type FreightAverage={store:string,marketplace:string,currency:string,average:string}

export function freightPrice(cost:FreightAverage){
  return cost.currency+' '+Number(cost.average).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:4})
}
