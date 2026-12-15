// Stable display order only. Preserve account IDs, GB/UK values and the order of other markets.
const priority = ['UK','DE','FR','ES','IT','NL','SE','PL','BE','IE']
function rank(code:string) {
  const index=priority.indexOf(code==='GB'?'UK':code)
  return index<0?priority.length:index
}
export function orderedCountries<T>(values:readonly T[]|undefined, code:(value:T)=>string=String):T[] {
  return [...(values??[])].sort((a,b)=>rank(code(a))-rank(code(b)))
}
export function orderedCountryMap<T>(values:Record<string,T>|undefined):Record<string,T> {
  return Object.fromEntries(orderedCountries(Object.entries(values??{}),([key])=>key))
}
