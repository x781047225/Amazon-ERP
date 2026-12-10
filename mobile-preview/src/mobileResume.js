const prefix='erp-mobile-view:'
const maxAge=12*60*60*1000
const tabs=['home','statistics','orders','products','ads','user','ranking','countrySales']
const rootTabs=tabs.slice(0,6)

function load(storage,key,now){
 try{
  const item=JSON.parse(storage?.getItem(key)||'null')
  if(item&&now-item.savedAt>=0&&now-item.savedAt<maxAge)return item.value
 }catch{}
 return null
}

export function resumeView(userId,session,local,now=Date.now()){
 const key=prefix+userId
 const view=load(session,key,now)
 if(view&&tabs.includes(view.tab))return view
 const tab=load(local,key,now)
 return rootTabs.includes(tab)?{tab}:null
}

export function saveView(userId,view,session,local,now=Date.now()){
 const key=prefix+userId
 try{session?.setItem(key,JSON.stringify({savedAt:now,value:view}))}catch{}
 if(rootTabs.includes(view.tab)){
  try{local?.setItem(key,JSON.stringify({savedAt:now,value:view.tab}))}catch{}
 }
}

export function forgetView(userId,session,local){
 for(const storage of [session,local]){
  try{storage?.removeItem(prefix+userId)}catch{}
 }
}
