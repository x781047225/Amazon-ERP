import {spawn} from 'node:child_process'
import {createConnection} from 'node:net'
import {mkdirSync,openSync,closeSync} from 'node:fs'
import {fileURLToPath} from 'node:url'

const root=fileURLToPath(new URL('../',import.meta.url))
const port=8788
function listening(){return new Promise(resolve=>{
  const socket=createConnection({host:'127.0.0.1',port})
  const done=value=>{socket.destroy();resolve(value)}
  socket.once('connect',()=>done(true));socket.once('error',()=>done(false));socket.setTimeout(1000,()=>done(false))
})}
function launch(){
  mkdirSync(root+'logs',{recursive:true})
  const log=openSync(root+'logs/mobile-api.log','a',0o600)
  try{return spawn(root+'backend/.venv/bin/python',['-m','uvicorn','app.main:app','--host','127.0.0.1','--port',String(port),'--no-access-log'],{
    cwd:root,stdio:['ignore',log,log],env:{...process.env,PYTHONPATH:root+'backend',ERP_SKIP_BOOTSTRAP:'1',PYTHONDONTWRITEBYTECODE:'1'},
  })}finally{closeSync(log)}
}
// Own only the child we create; never stop an existing ERP/API process.
export function apiGuardian({probe=listening,start=launch,report=()=>{}}={}){
  let child=null,checking=false,stopped=false
  return {
    async tick(){
      if(stopped||checking||child)return
      checking=true
      try{
        if(await probe()||stopped)return
        const proc=start();child=proc
        const exited=()=>{if(child===proc)child=null}
        proc.once('exit',exited)
        proc.once('error',()=>{exited();report('移动端 API 启动失败，请检查 logs/mobile-api.log')})
        report('已启动移动端 API：127.0.0.1:8788')
      }catch{report('移动端 API 启动失败，请检查 Python 环境及 logs/mobile-api.log')}
      finally{checking=false}
    },
    stop(){stopped=true;if(child){child.kill('SIGTERM');child=null}},
  }
}
export function mobileApiDevelopment(){return {
  name:'mobile-api-development',apply:'serve',
  async configureServer(server){
    // Explicit proxy settings are externally managed, including test backends.
    if(process.env.ERP_MOBILE_API_PROXY)return
    const guardian=apiGuardian({report:message=>server.config.logger.info(message)})
    const timer=setInterval(()=>guardian.tick(),5000);timer.unref()
    const stop=()=>{clearInterval(timer);guardian.stop();process.off('exit',stop)}
    process.once('exit',stop);server.httpServer?.once('close',stop)
    await guardian.tick()
  },
}}
