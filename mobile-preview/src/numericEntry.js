// Decimal strings avoid rounding while users are still entering an amount.
export function numericEntry(value,key,integer=false){
 const current=String(value??'')
 if(key==='clear')return ''
 if(key==='Backspace')return current.slice(0,-1)
 if(key==='.'&&!integer)return current.includes('.')?current:(current||'0')+'.'
 if(!/^[0-9]$/.test(key))return current
 if(current.length>=12||(integer&&current.length>=3))return current
 if(!integer&&current.includes('.')&&current.split('.')[1].length>=2)return current
 return current==='0'?key:current+key
}
export function validAdAmount(value){
 return /^\d+(?:\.\d{0,2})?$/.test(String(value??''))&&Number.isFinite(Number(value))&&Number(value)>0
}
