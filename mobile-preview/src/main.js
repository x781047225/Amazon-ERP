import {createApp} from 'vue'
import App from './MobileApp.vue'
import './style.css'
import './mobile-auth.css'
import {installViewportLock} from './viewportLock.js'
installViewportLock(document)
createApp(App).mount('#app')

// Cache only the built app shell; activate a waiting version only on user request.
if(import.meta.env.PROD&&window.isSecureContext&&'serviceWorker' in navigator){
 window.addEventListener('load',async()=>{try{
  const registration=await navigator.serviceWorker.register('/mobile/service-worker.js',{scope:'/mobile/'})
  const ready=()=>{if(registration.waiting)window.dispatchEvent(new Event('mobile:update-ready'))}
  ready();registration.addEventListener('updatefound',()=>registration.installing?.addEventListener('statechange',ready))
  let updating=false
  window.addEventListener('mobile:apply-update',()=>{if(registration.waiting){updating=true;registration.waiting.postMessage({type:'SKIP_WAITING'})}})
  navigator.serviceWorker.addEventListener('controllerchange',()=>{if(updating)location.reload()})
  window.addEventListener('focus',()=>registration.update().catch(()=>{}));registration.update().catch(()=>{})
 }catch{}})
}
