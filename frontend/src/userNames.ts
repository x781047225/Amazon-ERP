import {ref} from 'vue'
import {api} from './session'

const names=ref<Record<string,string>>({})
export async function refreshUserNames(){names.value=await api('/auth/user-names')}
export function displayUser(value:string|null|undefined){
 if(!value)return ''
 return value.split(' / ').map(username=>names.value[username]||username).join(' / ')
}
