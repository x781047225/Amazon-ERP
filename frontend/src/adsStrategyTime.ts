const zones:Record<string,string>={UK:'Europe/London',GB:'Europe/London',DE:'Europe/Berlin',FR:'Europe/Paris',IT:'Europe/Rome',ES:'Europe/Madrid',NL:'Europe/Amsterdam',BE:'Europe/Brussels',SE:'Europe/Stockholm',PL:'Europe/Warsaw',IE:'Europe/Dublin',US:'America/Los_Angeles',CA:'America/Los_Angeles',MX:'America/Mexico_City',JP:'Asia/Tokyo',AU:'Australia/Sydney',AE:'Asia/Dubai',SA:'Asia/Riyadh',SG:'Asia/Singapore',IN:'Asia/Kolkata'}
export const countries:Record<string,string>={UK:'英国',GB:'英国',DE:'德国',FR:'法国',IT:'意大利',ES:'西班牙',NL:'荷兰',BE:'比利时',SE:'瑞典',PL:'波兰',IE:'爱尔兰',US:'美国',CA:'加拿大',MX:'墨西哥',JP:'日本',AU:'澳大利亚',AE:'阿联酋',SA:'沙特',SG:'新加坡',IN:'印度'}
export const strategyZone=(country:string,profiles:any[]=[])=>profiles.find(p=>(p.country==='GB'?'UK':p.country)===(country==='GB'?'UK':country))?.timezone||zones[country]||'UTC'
export const strategyTimeName=(country:string,zone:string)=>zone==='America/Los_Angeles'?'美西时间':`${countries[country]||country||'站点'}时间`
export function normalizeStrategyTime(value:string,end=false){
 const m=String(value??'').trim().replace('：',':').match(/^(\d{1,2})(?::(\d{1,2}))?$/)
 if(!m)return null
 const h=Number(m[1]),min=Number(m[2]||0)
 return (h<=23&&min<=59||end&&h===24&&min===0)?`${String(h).padStart(2,'0')}:${String(min).padStart(2,'0')}`:null
}
export const overnight=(w:any)=>{const a=normalizeStrategyTime(w.start),b=normalizeStrategyTime(w.end,true);return !!a&&!!b&&b<a}
export function localDate(zone:string,at=new Date()){
 return new Intl.DateTimeFormat('en-CA',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit'}).format(at)
}
export function executionTime(stamp:string,zone:string){return new Date(stamp).toLocaleString('zh-CN',{timeZone:zone,hour12:false})}
const formatters=new Map<string,Intl.DateTimeFormat>()
function wallStamp(stamp:number,zone:string){
 if(!formatters.has(zone))formatters.set(zone,new Intl.DateTimeFormat('en-GB',{timeZone:zone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}))
 const p=Object.fromEntries(formatters.get(zone)!.formatToParts(new Date(stamp)).map(v=>[v.type,v.value]))
 return Date.UTC(Number(p.year),Number(p.month)-1,Number(p.day),Number(p.hour),Number(p.minute))
}
export function beijingClock(day:string,clock:string,zone:string,dayOffset=0){
 const value=normalizeStrategyTime(clock,true)
 if(!day||!value)return '—'
 const [y,m,d]=day.split('-').map(Number),[h,min]=value.split(':').map(Number)
 const wall=Date.UTC(y!,m!-1,d!+dayOffset,h!,min!),candidates:number[]=[]
 let guess=wall
 for(let i=0;i<3;i++)guess+=wall-wallStamp(guess,zone)
 for(const offset of [-120,-90,-60,-30,0,30,60,90,120]){
  const stamp=guess+offset*60000
  if(wallStamp(stamp,zone)===wall)candidates.push(stamp)
 }
 if(!candidates.length)return '夏令时跳时，该时刻不存在'
 return [...new Set(candidates)].sort((a,b)=>a-b).map(v=>new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(v))).join(' / ')
}
