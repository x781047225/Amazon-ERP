<script setup>
import {ref, watch, onMounted, onBeforeUnmount} from 'vue'
import {forgetView} from './mobileResume.js'
import {mobileApi} from './mobileApi.js'
import Icon from './Icon.vue'
import BusinessApp from './BusinessApp.vue'
import './live.css'
const user = ref(null), ready = ref(false), busy = ref(false), error = ref('')
watch(user,v=>document.body.classList.toggle('business-active',!!v))
const startupError=ref('')
const showChecking=ref(false)
let checkingTimer
const updateReady=ref(false)
function updateAvailable(){updateReady.value=true}
function updateApp(){if(document.querySelector('[role=dialog]'))return;window.dispatchEvent(new Event('mobile:apply-update'))}
const online=ref(navigator.onLine)
function connectivity(){online.value=navigator.onLine}
const username = ref(''), password = ref(''), remember = ref(false), visible = ref(false)
let generation = 0
function clearSession(message = '') {
  generation++
  user.value = null; password.value = ''
  error.value = message
}
let checkingSession=false,lastCheck=-Infinity
async function expired(){
 if(!user.value||checkingSession||performance.now()-lastCheck<3000)return
 checkingSession=true
 lastCheck=performance.now()
 const requestGeneration=generation
 try{
  await mobileApi('/auth/me')
 }catch(e){
  if(e.status===401&&requestGeneration===generation)clearSession('登录已过期，请重新登录。')
 }finally{
  checkingSession=false
 }
}
async function restore() {
  showChecking.value=false
  checkingTimer=setTimeout(()=>showChecking.value=true,600)
  ready.value = false; error.value = ''; startupError.value=''
  try { user.value = await mobileApi('/auth/me'); generation++ }
  catch (e) { if(e.status===401)clearSession();else startupError.value=e.message }
  finally { clearTimeout(checkingTimer);ready.value = true }
}
async function login() {
  if (busy.value) return
  if (!username.value.trim() || !password.value) { error.value = '请填写账号和密码。'; return }
  busy.value = true; error.value = ''
  try {
    user.value = await mobileApi('/auth/login', {username: username.value.trim(), password: password.value, remember_me: remember.value})
    password.value = ''; visible.value = false; generation++

  } catch (e) { error.value = e.message; password.value = '' }
  finally { busy.value = false }
}
async function logout() {
  if (busy.value) return
  busy.value = true; error.value = ''
  try { const id=user.value?.id; await mobileApi('/auth/logout', {}); forgetView(id,sessionStorage,localStorage); clearSession(); remember.value = false }
  catch (e) { error.value = e.message }
  finally { busy.value = false }
}
onMounted(() => { window.addEventListener('mobile:update-ready',updateAvailable); window.addEventListener('online',connectivity);window.addEventListener('offline',connectivity); window.addEventListener('mobile:unauthorized', expired); restore() })
onBeforeUnmount(() => {clearTimeout(checkingTimer);document.body.classList.remove('business-active');window.removeEventListener('mobile:update-ready',updateAvailable); window.removeEventListener('online',connectivity);window.removeEventListener('offline',connectivity); generation++; window.removeEventListener('mobile:unauthorized', expired) })
</script>
<template>
<div v-if="updateReady" class="pwa-update-banner" role="status">新版本已就绪<button @click="updateApp">更新页面</button></div>
<div v-if="!online" class="offline-banner" role="status">当前离线，联网后请刷新业务数据</div>
<BusinessApp v-if="ready&&user" :user="user" :auth-error="error" :auth-busy="busy" @logout="logout"/>
<div v-else-if="ready||showChecking" class="mobile-auth-shell">
  <aside class="mobile-auth-intro"><div class="mobile-brand"><span>RICH</span> RICH ERP</div><h1>随时掌握经营，<br>从这里开始。</h1><p>掌上工作台 · 移动端</p><div class="mobile-auth-intro-bottom">账号权限与 ERP 同步<br>操作留痕，来源可查</div></aside>
  <main class="mobile-auth-panel">
    <div v-if="!ready" class="mobile-session-loading" role="status"><span class="mobile-brand-mark">RICH</span><p>正在检查登录状态…</p></div>
    <div v-else-if="startupError" class="mobile-session-loading" role="alert">
      <p>{{startupError}}</p><button class="mobile-primary" @click="restore">重试连接</button>
    </div>
    <template v-else-if="!user">
      <header class="mobile-login-heading"><span class="mobile-brand-mark">RICH</span><span class="mobile-platform">移动端</span><h2>欢迎回来</h2><p>登录你的 ERP 账号</p></header>
      <form class="mobile-login-form" @submit.prevent="login" :aria-busy="busy">
        <label for="mobile-username">账号</label>
        <div class="mobile-input"><Icon name="user" :size="19"/><input id="mobile-username" v-model="username" name="username" autocomplete="username" autocapitalize="none" :spellcheck="false" placeholder="请输入账号" maxlength="64" :disabled="busy" required/></div>
        <label for="mobile-password">密码</label>
        <div class="mobile-input"><Icon name="shield" :size="19"/><input id="mobile-password" v-model="password" name="password" :type="visible?'text':'password'" autocomplete="current-password" placeholder="请输入密码" maxlength="128" :disabled="busy" required/><button type="button" class="mobile-password-toggle" :aria-label="visible?'隐藏密码':'显示密码'" :aria-pressed="visible" @click="visible=!visible">{{visible?'隐藏':'显示'}}</button></div>
        <label class="mobile-remember"><input type="checkbox" v-model="remember" :disabled="busy"/>保持登录 30 天</label>
        <p v-if="error" class="mobile-form-error" role="alert">{{error}}</p>
        <button class="mobile-primary" type="submit" :disabled="busy">{{busy?'正在登录…':'登录'}}</button>
        <p class="mobile-login-help">使用现有 ERP 账号；忘记密码请联系管理员。</p>
      </form>
      <footer class="mobile-login-footer"><Icon name="shield" :size="15"/>移动端操作将保留来源记录</footer>
    </template>
  </main>
</div>
</template>
