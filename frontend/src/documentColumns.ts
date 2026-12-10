import {ref,watch} from 'vue'
import {session} from './session'
export type DocumentColumn={key:string,label:string,default?:boolean}
export function useDocumentColumns(scope:string,options:DocumentColumn[]){
 const defaults=()=>options.filter(c=>c.default!==false).map(c=>c.key)
 const storageKey=`erp:document-columns:v1:${session.value?.username||'guest'}:${scope}`
 const keys=ref(defaults())
 try{const saved=JSON.parse(localStorage.getItem(storageKey)||'null');if(Array.isArray(saved)){const valid=[...new Set<string>(saved.filter(k=>typeof k==='string'&&options.some(c=>c.key===k)))];if(valid.length)keys.value=valid}}catch{}
 watch(keys,value=>{try{localStorage.setItem(storageKey,JSON.stringify(value))}catch{}},{deep:true})
 return {keys,options,defaults}
}
