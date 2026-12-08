import {createHash} from 'node:crypto'
export function mobilePwa(){return {name:'mobile-pwa',apply:'build',enforce:'post',generateBundle(_,bundle){
 const assets=Object.keys(bundle).filter(p=>p.startsWith('assets/')).map(p=>'/mobile/'+p)
 const version=createHash('sha256').update(assets.join('|')).digest('hex').slice(0,12)
 const urls=['/mobile/','/mobile/manifest.webmanifest','/mobile/icons/rich-180.png','/mobile/icons/rich-192.png','/mobile/icons/rich-512.png',...assets]
 this.emitFile({type:'asset',fileName:'service-worker.js',source:`const CACHE='rich-mobile-${version}';const FILES=${JSON.stringify(urls)};
self.addEventListener('message',event=>{if(event.data?.type==='SKIP_WAITING')self.skipWaiting()});
self.addEventListener('install',event=>event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(FILES))));
self.addEventListener('activate',event=>event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(key=>key.startsWith('rich-mobile-')&&key!==CACHE).map(key=>caches.delete(key)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',event=>{const request=event.request,url=new URL(request.url);if(request.method!=='GET'||url.origin!==self.location.origin||!url.pathname.startsWith('/mobile/'))return;
if(request.mode==='navigate'){event.respondWith(fetch(request).catch(()=>caches.match('/mobile/')));return}
if(FILES.includes(url.pathname))event.respondWith(caches.open(CACHE).then(async cache=>(await cache.match(request))||fetch(request)));
});`})
}}}
