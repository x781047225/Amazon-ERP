export type ShippingWarehouse={id:number,name:string,store?:string|null}
export function warehousesForStore(warehouses:ShippingWarehouse[],store?:string){
 return store?warehouses.filter(w=>store.split(',').includes(w.store||'')):warehouses
}
// List filters can contain several values; a single plan can only inherit one.
export function singleFilter(value:unknown):string{
 const values=String(value??'').split(',').filter(Boolean)
 return values.length===1?values[0]:''
}
