import http from 'node:http'
import https from 'node:https'
import {readFileSync,createReadStream,statSync} from 'node:fs'
import {resolve,extname} from 'node:path'
import {fileURLToPath} from 'node:url'
const root=fileURLToPath(new URL('../',import.meta.url)),dist=resolve(root,'mobile-preview/dist'),certs=resolve(root,'config/mobile-pwa')
const host=process.env.ERP_PWA_HOST||'127.0.0.1',httpPort=Number(process.env.ERP_PWA_SETUP_PORT||5177),httpsPort=Number(process.env.ERP_PWA_PORT||5178)
const profile=process.env.ERP_PWA_PROFILE||resolve(certs,'test-ca.mobileconfig')
const origin=`https://${host}:${httpsPort}`
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.png':'image/png','.svg':'image/svg+xml','.webmanifest':'application/manifest+json'}
function send(res,code,body,type='text/plain; charset=utf-8'){res.writeHead(code,{'Content-Type':type,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});res.end(body)}
function setup(req,res){
 if(req.method!=='GET'&&req.method!=='HEAD')return send(res,405,'Method not allowed')
 if(req.url==='/test-ca.mobileconfig'){res.writeHead(200,{'Content-Type':'application/x-apple-aspen-config','Content-Disposition':'attachment; filename="test-ca.mobileconfig"','Cache-Control':'no-store'});return res.end(readFileSync(profile))}
 if(req.url!=='/'&&req.url!=='/setup')return send(res,404,'Not found')
 send(res,200,`<!doctype html><html lang="zh-CN"><meta name="viewport" content="width=device-width,initial-scale=1"><meta charset="UTF-8"><title>RICH iPhone 测试安装</title><style>body{font:16px -apple-system,sans-serif;background:#eef3ef;color:#263e33;margin:0;padding:28px 22px;line-height:1.8}main{max-width:580px;margin:auto}h1{font-size:27px}a.button{display:block;background:#2b634e;color:white;padding:13px;text-align:center;border-radius:12px;text-decoration:none;margin:18px 0}li{margin:14px 0}small{color:#647d6c}code{font-size:13px;word-break:break-all}</style><main><h1>RICH ERP · iPhone 测试</h1><p>手机与电脑连接同一 Wi-Fi。首次安装一次测试证书，以后直接点主屏幕图标进入。</p><ol><li>用 Safari 下载下方证书描述文件。它只包含 <b>本机测试根证书</b> 证书，不含设备管理、VPN 或账号配置。</li><li>打开“设置 → 通用 → VPN 与设备管理”，安装“本机 PWA 测试证书”。</li><li>打开“设置 → 通用 → 关于本机 → 证书信任设置”，对 <b>本机测试根证书</b> 启用完全信任。</li><li>返回 Safari 打开应用入口。通过 ERP 账号登录；点分享 → 添加到主屏幕（如有“作为网页 App 打开”，保持开启）。</li></ol><a class="button" href="/test-ca.mobileconfig">1. 下载测试证书</a><a class="button" href="${origin}/mobile/">2. 打开 RICH ERP</a><small>证书让 iPhone 信任本电脑签发的本地 HTTPS 连接；私钥保存在本电脑。测试结束可在“VPN 与设备管理”删除该描述文件。无需绕过 Safari 安全警告。电脑和测试服务需要保持运行。</small><p><code>${origin}/mobile/</code></p></main></html>`,'text/html; charset=utf-8')
}
function app(req,res){
 res.setHeader('X-Content-Type-Options','nosniff');res.setHeader('Referrer-Policy','same-origin')
 const url=new URL(req.url,origin)
 if(url.pathname.startsWith('/api/')){
  if(req.headers.origin&&req.headers.origin!==origin)return send(res,403,'Origin not allowed')
  const headers={...req.headers,host:'127.0.0.1:8788','x-forwarded-proto':'https','x-forwarded-host':`${host}:${httpsPort}`};delete headers['x-forwarded-for']
  const upstream=http.request({hostname:'127.0.0.1',port:8788,path:req.url,method:req.method,headers,timeout:130000},reply=>{res.writeHead(reply.statusCode,url.pathname==='/api/mobile/image'&&reply.statusCode===200?reply.headers:{...reply.headers,'cache-control':'no-store'});reply.pipe(res)})
  upstream.on('timeout',()=>upstream.destroy());upstream.on('error',()=>{if(!res.headersSent)send(res,502,'{"detail":"移动端服务暂时不可用"}','application/json');else res.end()});req.on('aborted',()=>upstream.destroy());req.pipe(upstream);return
 }
 if(!['GET','HEAD'].includes(req.method))return send(res,405,'Method not allowed')
 if(url.pathname==='/'){res.writeHead(302,{Location:'/mobile/'});return res.end()}
 if(!url.pathname.startsWith('/mobile/'))return send(res,404,'Not found')
 let path;try{path=resolve(dist,decodeURIComponent(url.pathname.slice('/mobile/'.length))||'index.html')}catch{return send(res,400,'Bad path')}
 if(!path.startsWith(dist+'/'))return send(res,404,'Not found')
 try{if(!statSync(path).isFile())return send(res,404,'Not found')}catch{return send(res,404,'Not found')}
 res.writeHead(200,{'Content-Type':types[extname(path)]||'application/octet-stream','Cache-Control':url.pathname.includes('/assets/')?'public, max-age=31536000, immutable':'no-cache',...(url.pathname.endsWith('/service-worker.js')?{'Service-Worker-Allowed':'/mobile/'}:{})})
 if(req.method==='HEAD')return res.end();createReadStream(path).pipe(res)
}
const setupServer=http.createServer(setup),appServer=https.createServer({key:readFileSync(resolve(certs,'server.key')),cert:readFileSync(resolve(certs,'server.crt'))},app)
setupServer.listen(httpPort,host,()=>console.log(`iPhone setup: http://${host}:${httpPort}/`));appServer.listen(httpsPort,host,()=>console.log(`PWA: ${origin}/mobile/`))
function stop(){setupServer.close();appServer.close();setTimeout(()=>process.exit(),1500).unref()}
process.on('SIGTERM',stop);process.on('SIGINT',stop)
