<script setup lang="ts">
import {computed, onMounted, onUnmounted, ref, watch} from 'vue'
import {ElMessage, ElMessageBox} from 'element-plus'
import {api, can, session} from './session'
import PayrollSummary from './PayrollSummary.vue'
import EnterprisePeoplePanel from './EnterprisePeoplePanel.vue'

type Kind = 'income' | 'expense' | 'transfer' | 'exchange'
type PeoplePage = 'employees' | 'attendance' | 'contributions'
type Page = 'books' | 'public' | 'settings' | 'payroll' | PeoplePage
type Company = {id:number; name:string; store:string|null}
type CompanyProfile = Company & {
  license_number?:string; address?:string; legal_representative?:string; phone?:string;
  established_on?:string|null; email?:string; platform_phone?:string; business_scope?:string; registered_capital?:string|null
}
type Book = {id:number; company_id:number; name:string; currency:string; opening_balance:string; balance:string; has_entries:boolean; account_hint?:string|null}
type Account = {id:number; company_id:number; name:string; wallets:Book[]; account_hint?:string|null}
type Receipt = {id:number; url:string}
type Entry = {
  id:number; book_id:number; to_book_id:number|null; kind:Kind; posted_on:string; date:string; time:string|null;
  received_on:string|null; posted_time:string|null; received_time:string|null; amount:string; received_amount:string|null; category:string; counterparty:string; note:string;
  is_public:boolean; actor:string; receipts:Receipt[]; editable:boolean; reconcilable:boolean; revision:string; reconciled_at:string|null;
  company_name:string; book_name:string; currency:string; to_book_name:string|null; to_currency:string|null
}
type Summary = {category:string; currency:string; expense:string; income:string; net:string}

const path = '/enterprise-ledger'
const kinds:Record<Kind,string> = {income:'收入', expense:'支出', transfer:'转账', exchange:'换汇'}
const categories = ['亚马逊回款','采购','运费','工资','社保','仓租','仓库人工','办公室租金','水电','办公费用','手续费','公司间往来','其他']
const currencies = ['CNY','GBP','EUR','USD','JPY','HKD','CAD','AUD','PLN','SEK']
const canViewBooks = computed(()=>can('enterprise-ledger'))
const canViewPublic = computed(()=>can('enterprise-ledger.public'))
const canViewSettings = computed(()=>can('enterprise-ledger.company'))
const canViewEmployees = computed(()=>can('enterprise-ledger.employees'))
const canViewAttendance = computed(()=>['attendance','payslips','self'].some(tab=>can('enterprise-ledger.'+tab)))
const canViewContributions = computed(()=>can('enterprise-ledger.contributions'))
const page = ref<Page>(canViewBooks.value?'books':canViewPublic.value?'public':canViewEmployees.value?'employees':
  canViewAttendance.value?'attendance':canViewContributions.value?'contributions':'settings')
const peoplePage = computed<PeoplePage|null>(()=>
  page.value==='employees'||page.value==='attendance'||page.value==='contributions'?page.value:null)
const companies = ref<Company[]>([])
const companyProfiles = ref<CompanyProfile[]>([])
const publicCompanies = ref<Pick<Company,'id'|'name'>[]>([])
const storeOptions = computed(()=>session.value?.stores??[])
const books = ref<Book[]>([])
const selectedBook = ref<number|null>(null)
const ledgerCompanies = ref<number[]>([])
const publicCompany = ref<number|null>(null)
const rows = ref<Entry[]>([])
const summary = ref<Summary[]>([])
const ledgerKind = ref<Kind|null>(null)
const publicKind = ref<Kind|null>(null)
const entryKind = computed({
  get:()=>page.value==='public'?publicKind.value:ledgerKind.value,
  set:value=>{if(page.value==='public')publicKind.value=value;else ledgerKind.value=value},
})
const ledgerSearch = ref({category:'',payer:'',payee:''})
const publicSearch = ref({category:'',payer:'',payee:''})
const search = computed(()=>page.value==='public'?publicSearch.value:ledgerSearch.value)
const selectedEntryIds = ref<number[]>([])
const reconciling = ref(false)
const canReconcile = computed(()=>can('enterprise-ledger','reconcile'))
const canManageBooks = computed(()=>session.value?.is_admin===true)
const typeCounts = ref<Partial<Record<Kind,number>>>({})
const typeBars = computed(()=>Object.entries(kinds).map(([key,label])=>({
  kind:key,label,count:typeCounts.value[key as Kind]??0,
})))
const maxTypeCount = computed(()=>Math.max(1,...typeBars.value.map(bar=>bar.count)))
const pageNumber = ref(1)
const pageSize = ref(25)
const dateOrder = ref<'asc'|'desc'>('desc')
const total = ref(0)
const busy = ref(false)
const saving = ref(false)
const error = ref('')
const operable = computed(()=>can('enterprise-ledger','operate'))
const canConfigure = computed(()=>can('enterprise-ledger.company','operate'))
const companyNames = computed(()=>new Map(companies.value.map(company=>[company.id,company.name])))
const bookMap = computed(()=>new Map(books.value.map(book=>[book.id,book])))
const accounts = computed(()=>{
  const grouped=new Map<string,Account>()
  for(const book of books.value){
    const key=JSON.stringify([book.company_id,book.name])
    const account=grouped.get(key)
    if(account)account.wallets.push(book)
    else grouped.set(key,{id:book.id,company_id:book.company_id,name:book.name,wallets:[book],account_hint:book.account_hint})
  }
  return [...grouped.values()]
})
const bookCards = computed(()=>accounts.value.filter(account=>!ledgerCompanies.value.length||ledgerCompanies.value.includes(account.company_id)))
const activeAccount = computed(()=>bookCards.value.find(account=>account.id===selectedBook.value))
const selectedWallets = computed(()=>accounts.value.find(account=>account.id===selectedBook.value)?.wallets??[])
function currentDate() {
  return new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date())
}
const ledgerDates = ref<[string,string] | null>(null)
const publicDates = ref<[string,string] | null>([currentDate().slice(0,7)+'-01',currentDate()])
const dates = computed({
  get:()=>page.value==='public'?publicDates.value:ledgerDates.value,
  set:value=>{if(page.value==='public')publicDates.value=value;else ledgerDates.value=value},
})

function money(value:string|undefined|null,currency?:string) {
  if(value==null)return '—'
  const [whole,fraction='']=String(value).split('.')
  return [currency,whole!.replace(/\B(?=(\d{3})+(?!\d))/g,',')+'.'+fraction.padEnd(2,'0')].filter(Boolean).join(' ')
}
function asError(cause:unknown) {
  return cause instanceof Error?cause.message:'操作失败，请重试'
}

async function loadOverview() {
  const result=await api(path+'/overview')
  companies.value=result.companies
  books.value=result.books
  ledgerCompanies.value=ledgerCompanies.value.filter(id=>companies.value.some(company=>company.id===id))
  if(!bookCards.value.some(book=>book.id===selectedBook.value))selectedBook.value=null
}
let sequence=0
let searchTimer:number|undefined
async function loadEntries() {
  const request=++sequence
  if(page.value==='settings'||page.value==='payroll'||peoplePage.value){
    rows.value=[];summary.value=[];total.value=0;busy.value=false
    return
  }
  const params=new URLSearchParams({page:String(pageNumber.value),page_size:String(pageSize.value),date_order:dateOrder.value})
  if(page.value==='public'){
    params.set('public_only','true')
    if(publicCompany.value!=null)params.set('company_id',String(publicCompany.value))
  }else{
    if(selectedBook.value!=null)params.set('account_id',String(selectedBook.value))
    for(const id of ledgerCompanies.value)params.append('company_ids',String(id))
  }
  if(entryKind.value!=null)params.set('kind',entryKind.value)
  for(const [field,value] of Object.entries(search.value)){
    if(value.trim())params.set(field,value.trim())
  }
  if(dates.value?.length===2){
    params.set('start',dates.value[0])
    params.set('end',dates.value[1])
  }
  busy.value=true
  error.value=''
  try{
    const result=await api(path+'/entries?'+params)
    if(request===sequence){
      rows.value=result.rows
      summary.value=result.summary
      total.value=result.total
      typeCounts.value=result.type_counts??{}
    }
  }catch(cause){
    if(request===sequence)error.value=asError(cause)
  }finally{
    if(request===sequence)busy.value=false
  }
}
function refreshEntries(){
  window.clearTimeout(searchTimer)
  pageNumber.value=1
  selectedEntryIds.value=[]
  rows.value=[];summary.value=[];total.value=0
  void loadEntries()
}
function sortDates({order}:{order:'ascending'|'descending'|null}){
  const nextOrder=order==='ascending'?'asc':'desc'
  if(nextOrder===dateOrder.value)return
  dateOrder.value=nextOrder
  refreshEntries()
}
function scheduleSearch(){
  window.clearTimeout(searchTimer)
  searchTimer=window.setTimeout(refreshEntries,250)
}
function chooseBook(id:number){
  selectedBook.value=selectedBook.value===id?null:id
  refreshEntries()
}
function filterBooks(){
  if(!bookCards.value.some(book=>book.id===selectedBook.value))selectedBook.value=null
  refreshEntries()
}
async function loadPublicCompanies(){
  if(!canViewPublic.value)return
  publicCompanies.value=await api(path+'/public-companies')
  if(publicCompany.value!==null&&!publicCompanies.value.some(company=>company.id===publicCompany.value))publicCompany.value=null
}
async function reload(){
  try{
    if(canViewBooks.value)await loadOverview()
    if(page.value==='settings')await loadCompanyProfiles()
    if(page.value==='public')await loadPublicCompanies()
    await loadEntries()
  }catch(cause){error.value=asError(cause)}
}
watch(page,async value=>{
  typeCounts.value={}
  refreshEntries()
  if(value==='public'){
    try{await loadPublicCompanies()}catch(cause){error.value=asError(cause)}
  } else if(value==='settings'){
    try{await loadCompanyProfiles()}catch(cause){error.value=asError(cause)}
  }
})
onMounted(()=>{
  window.addEventListener('paste',pasteReceipts)
  void reload()
})
onUnmounted(()=>{
  window.clearTimeout(searchTimer)
  window.removeEventListener('paste',pasteReceipts)
})

const settingDialog=ref<'company'|'book'|null>(null)
const settingId=ref<number|null>(null)
const companyForm=ref({
  name:'',store:'',license_number:'',address:'',legal_representative:'',phone:'',established_on:'',email:'',platform_phone:'',business_scope:'',registered_capital:'',
})
const companyFields = [
  {key:'license_number', label:'营业执照号', max:80},
  {key:'address', label:'地址', max:300},
  {key:'legal_representative', label:'法人', max:100},
  {key:'phone', label:'手机号', max:40},
  {key:'platform_phone', label:'后台绑定手机', max:40},
  {key:'email', label:'企业邮箱', max:254},
  {key:'business_scope', label:'经营范围', max:3000},
] as const
async function loadCompanyProfiles(){
  companyProfiles.value=await api(path+'/settings/companies')
}
type BalanceForm = {currency:string; opening_balance:string; existing:boolean; used:boolean}
const bookForm=ref({company_id:0,name:'',balances:[] as BalanceForm[],account_number:''})
const configuredAccountHint=ref<string|null>(null)
const clearAccountNumber=ref(false)
const bookLocked=computed(()=>bookForm.value.balances.some(balance=>balance.used))
function addCurrency(currency=''){
  bookForm.value.balances.push({currency,opening_balance:'0',existing:false,used:false})
}
function configureCompany(company?:CompanyProfile){
  settingId.value=company?.id??null
  companyForm.value={
    name:company?.name??'',store:company?company.store??'':storeOptions.value.length===1?storeOptions.value[0]!:'',
    license_number:company?.license_number??'',address:company?.address??'',legal_representative:company?.legal_representative??'',
    established_on:company?.established_on??'',email:company?.email??'',platform_phone:company?.platform_phone??'',
    phone:company?.phone??'',business_scope:company?.business_scope??'',registered_capital:company?.registered_capital??'',
  }
  settingDialog.value='company'
}
function configureBook(account?:Account){
  settingId.value=account?.id??null
  configuredAccountHint.value=account?.account_hint??null
  clearAccountNumber.value=false
  bookForm.value={
    company_id:account?.company_id??ledgerCompanies.value[0]??companies.value[0]?.id??0,
    name:account?.name??'',
    account_number:'',
    balances:account?.wallets.map(wallet=>({
      currency:wallet.currency,opening_balance:wallet.opening_balance,existing:true,used:wallet.has_entries,
    }))??[],
  }
  if(!account)addCurrency('CNY')
  settingDialog.value='book'
}
async function saveSettings(){
  const type=settingDialog.value
  if(!type||(type==='company'?!canConfigure.value:!canManageBooks.value))return
  const {company_id,name,balances,account_number}=bookForm.value
  const values=type==='company'?{...companyForm.value,established_on:companyForm.value.established_on||null,registered_capital:companyForm.value.registered_capital.trim()||null}:{company_id,name,
    account_number:clearAccountNumber.value?'':account_number.trim()||undefined,
    balances:balances.map(balance=>({
    currency:balance.currency.trim().toUpperCase(),opening_balance:balance.opening_balance.trim()||'0',
  }))}
  if(!values.name.trim()){ElMessage.warning('请填写名称');return}
  if(type==='company'&&!companyForm.value.store){ElMessage.warning('请选择绑定店铺');return}
  if(type==='book'&&balances.some(balance=>!balance.currency.trim())){
    ElMessage.warning('请选择每行币种');return
  }
  saving.value=true
  try{
    await api(path+'/settings/'+(type==='company'?'companies':'accounts')+(settingId.value==null?'':'/'+settingId.value),values)
    settingDialog.value=null
    await reload()
    ElMessage.success('已保存')
  }catch(cause){ElMessage.error(asError(cause))}
  finally{saving.value=false}
}

function requestId(){
  const bytes=crypto.getRandomValues(new Uint8Array(16))
  bytes[6]=(bytes[6]!&15)|64
  bytes[8]=(bytes[8]!&63)|128
  const hex=Array.from(bytes,byte=>byte.toString(16).padStart(2,'0')).join('')
  return [hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join('-')
}
function newEntry(){
  return {request_id:requestId(),book_id:null as number|null,to_book_id:null as number|null,
    kind:'expense' as Kind,posted_on:currentDate(),posted_time:null as string|null,
    received_on:null as string|null,received_time:null as string|null,
    amount:'',received_amount:'',category:'',counterparty:'',note:'',is_public:page.value==='public'}
}
const entryForm=ref(newEntry())
const entryDialog=ref(false)
const entryAccountId=ref<number|null>(null)
const counterpartyAccount=ref('')
const entryWallets=computed(()=>accounts.value.find(account=>account.id===entryAccountId.value)?.wallets??[])
function selectEntryAccount(){
  const [first]=entryWallets.value
  entryForm.value.book_id=entryWallets.value.length===1?first!.id:null
  resetDestination()
}
const uploadPending=ref<File[]>([])
const savedEntryId=ref<number|null>(null)
const editingEntry=ref<Entry|null>(null)
const removeReceiptIds=ref<number[]>([])
const retainedReceipts=computed(()=>editingEntry.value?.receipts.filter(image=>!removeReceiptIds.value.includes(image.id))??[])
const moving=computed(()=>entryForm.value.kind==='transfer'||entryForm.value.kind==='exchange')
const destinationBooks=computed(()=>{
  const source=bookMap.value.get(entryForm.value.book_id??0)
  return books.value.filter(book=>source&&source.company_id===book.company_id&&book.id!==source.id&&
    (entryForm.value.kind==='exchange'?book.currency!==source.currency:book.currency===source.currency))
})
function resetDestination(){
  entryForm.value.to_book_id=null
  entryForm.value.received_on=null
  entryForm.value.received_time=null
  entryForm.value.received_amount=''
}
function openEntry(){
  editingEntry.value=null
  counterpartyAccount.value=''
  removeReceiptIds.value=[]
  entryForm.value=newEntry()
  entryAccountId.value=selectedBook.value??(page.value==='books'?bookCards.value:accounts.value)[0]?.id??null
  selectEntryAccount()
  uploadPending.value=[]
  savedEntryId.value=null
  entryDialog.value=true
}

function queueReceipts(files:File[]){
  for(const file of files){
    if(!['image/jpeg','image/png','image/webp'].includes(file.type)){ElMessage.warning('请选择 JPG、PNG 或 WebP 图片');continue}
    if(file.size>8*1024*1024){ElMessage.warning('每张图片不能超过 8 MB');continue}
    uploadPending.value.push(file)
  }
}
function selectFiles(event:Event){
  const input=event.target as HTMLInputElement
  queueReceipts(Array.from(input.files??[]))
  input.value=''
}
function pasteReceipts(event:ClipboardEvent){
  if(saving.value||(!entryDialog.value&&!(receiptDialog.value&&receiptEntry.value?.editable)))return
  const clipboard=event.clipboardData
  if(!clipboard)return
  const images=Array.from(clipboard.files).filter(file=>file.type.startsWith('image/'))
  if(!images.length){
    for(const item of Array.from(clipboard.items)){
      if(item.kind!=='file'||!item.type.startsWith('image/'))continue
      const image=item.getAsFile()
      if(image)images.push(image)
    }
  }
  if(!images.length)return
  event.preventDefault()
  queueReceipts(images)
}
function encodeImage(file:File):Promise<string>{
  return new Promise((resolve,reject)=>{
    const reader=new FileReader()
    reader.onerror=()=>reject(new Error('无法读取图片'))
    reader.onload=()=>resolve(String(reader.result).split(',')[1]??'')
    reader.readAsDataURL(file)
  })
}
async function uploadReceipts(id:number){
  while(uploadPending.value.length){
    const image=await api(path+'/entries/'+id+'/receipts',{content:await encodeImage(uploadPending.value[0]!)})
    uploadPending.value.shift()
    if(receiptEntry.value?.id===id)receiptEntry.value.receipts.push(image)
  }
}
async function detectInternalTransfer(){
  const form=entryForm.value
  const number=counterpartyAccount.value.trim()
  if(moving.value||!number)return false
  const match=await api(path+'/match-account',{book_id:form.book_id,account_number:number})
  if(!match.book_id)return false
  if(form.kind==='income'){
    form.to_book_id=form.book_id
    form.book_id=match.book_id
    entryAccountId.value=accounts.value.find(account=>account.wallets.some(wallet=>wallet.id===match.book_id))?.id??null
    form.received_on=form.posted_on
    form.received_time=form.posted_time
    form.posted_time=null
  }else{
    form.to_book_id=match.book_id
  }
  form.kind='transfer'
  form.counterparty=''
  form.category='转账'
  counterpartyAccount.value=''
  ElMessage.info('已识别内部账户，请核对转账信息后保存')
  return true
}
async function saveEntry(){
  if(!savedEntryId.value&&(!entryForm.value.book_id||(moving.value&&!entryForm.value.to_book_id))){
    ElMessage.warning('请选择账本和币种')
    return
  }
  if(!savedEntryId.value&&(!entryForm.value.amount||!entryForm.value.posted_on)){
    ElMessage.warning('请填写日期和金额')
    return
  }
  saving.value=true
  try{
    if(!savedEntryId.value){
      if(await detectInternalTransfer())return
      if(entryForm.value.kind==='expense'&&!entryForm.value.category.trim()&&entryForm.value.note.includes('货款')){
        entryForm.value.category='采购'
      }
      if(!entryForm.value.category.trim()){
        ElMessage.warning('请选择分类')
        return
      }
      const {request_id,...f}=entryForm.value
      const values={...f,
        to_book_id:moving.value?f.to_book_id:null,
        counterparty:moving.value?'':f.counterparty,
        received_amount:f.kind==='exchange'?f.received_amount||null:null,
        received_on:moving.value?f.received_on:null,
        received_time:moving.value&&f.received_on?f.received_time:null,
      }
      const row=editingEntry.value
      const result=row
        ?await api(path+'/entries/'+row.id+'/edit',{...values,revision:row.revision,remove_receipt_ids:removeReceiptIds.value})
        :await api(path+'/entries',{...values,request_id})
      savedEntryId.value=result.id
    }
    await uploadReceipts(savedEntryId.value!)
    entryDialog.value=false
    ElMessage.success('流水已保存')
  }catch(cause){ElMessage.error((savedEntryId.value?'流水已保存，凭证上传失败。':'')+asError(cause))}
  finally{saving.value=false;await reload()}
}

const receiptEntry=ref<Entry|null>(null)
const receiptDialog=ref(false)
function openReceipts(row:Entry){
  receiptEntry.value={...row,receipts:[...row.receipts]}
  uploadPending.value=[]
  receiptDialog.value=true
}
async function saveReceipts(){
  if(!receiptEntry.value)return
  saving.value=true
  try{await uploadReceipts(receiptEntry.value.id);ElMessage.success('凭证已上传')}
  catch(cause){ElMessage.error(asError(cause))}
  finally{saving.value=false;await loadEntries()}
}
function selectEntries(selected:Entry[]){
  selectedEntryIds.value=selected.filter(row=>row.reconcilable).map(row=>row.id)
}
async function reconcileEntries(ids:number[]){
  try{
    await ElMessageBox.confirm(
      `核算后，这 ${ids.length} 笔流水的内容和凭证将锁定。`,
      '确认核算',{type:'warning',confirmButtonText:'核算',cancelButtonText:'取消'},
    )
  }catch{return}
  reconciling.value=true
  try{
    const result=await api(path+'/entries/reconcile',{ids})
    ElMessage.success(result.changed?`已核算 ${result.changed} 笔`:'所选流水已核算')
  }catch(cause){ElMessage.error(asError(cause))}
  finally{
    reconciling.value=false
    selectedEntryIds.value=[]
    await reload()
  }
}
function openEntryEdit(row:Entry){
  editingEntry.value=row
  counterpartyAccount.value=''
  removeReceiptIds.value=[]
  entryAccountId.value=accounts.value.find(account=>account.wallets.some(wallet=>wallet.id===row.book_id))?.id??null
  entryForm.value={
    ...newEntry(),
    book_id:row.book_id,to_book_id:row.to_book_id,kind:row.kind,
    posted_on:row.posted_on,posted_time:row.posted_time,received_on:row.received_on,received_time:row.received_time,
    amount:row.amount,received_amount:row.received_amount??'',counterparty:row.counterparty,
    category:row.category,note:row.note,is_public:row.is_public,
  }
  uploadPending.value=[]
  savedEntryId.value=null
  entryDialog.value=true
}
const arrivalEntry=ref<Entry|null>(null)
const arrivalDialog=ref(false)
const arrivalDate=ref('')
const arrivalTime=ref<string|null>(null)
function openArrival(row:Entry){
  arrivalEntry.value=row
  arrivalDate.value=currentDate()
  arrivalTime.value=null
  arrivalDialog.value=true
}
async function confirmArrival(){
  if(!arrivalEntry.value||!arrivalDate.value)return
  saving.value=true
  try{
    await api(path+'/entries/'+arrivalEntry.value.id+'/receive',{received_on:arrivalDate.value,received_time:arrivalTime.value})
    arrivalDialog.value=false
    await reload()
    ElMessage.success('已确认到账')
  }catch(cause){ElMessage.error(asError(cause))}
  finally{saving.value=false}
}
function internalExchange(row:Entry){
  return page.value==='books'&&selectedWallets.value.some(wallet=>wallet.id===row.book_id)&&
    selectedWallets.value.some(wallet=>wallet.id===row.to_book_id)
}
function incoming(row:Entry){
  return page.value==='books'&&!internalExchange(row)&&selectedWallets.value.some(wallet=>wallet.id===row.to_book_id)
}
function entryCurrency(row:Entry){
  if(internalExchange(row))return row.currency+' → '+row.to_currency
  return incoming(row)?row.to_currency:row.currency
}
function signedAmount(row:Entry){
  const source=money(row.amount)
  const destination=money(row.received_amount)
  if(internalExchange(row))return '−'+source+' → +'+destination
  if(incoming(row))return (row.received_on?'+':'')+destination
  return (row.kind==='income'?'+':'−')+source
}
</script>

<template>
  <section class="panel ledger-panel">
    <el-tabs v-model="page">
      <el-tab-pane v-if="canViewEmployees" label="员工" name="employees"/>
      <el-tab-pane v-if="canViewAttendance" label="考勤" name="attendance"/>
      <el-tab-pane v-if="canViewContributions" label="社保公积金" name="contributions"/>
      <el-tab-pane v-if="can('enterprise-ledger.payslips')" label="薪酬" name="payroll"/>
      <el-tab-pane v-if="canViewBooks" label="企业账本"  name="books"/>
      <el-tab-pane v-if="canViewPublic" label="公共支出" name="public"/>
      <el-tab-pane v-if="canViewSettings" label="企业信息" name="settings"/>
    </el-tabs>
    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon/>
    <EnterprisePeoplePanel v-if="peoplePage" :key="peoplePage" :page="peoplePage"/>
    <PayrollSummary v-else-if="page==='payroll'"/>
    <template v-else-if="page!=='settings'">
      <template v-if="page==='books'">
        <div class="ledger-toolbar ledger-card-toolbar">
          <el-select v-model="ledgerCompanies" multiple collapse-tags collapse-tags-tooltip filterable clearable
            placeholder="全部企业" aria-label="账本所属企业" @change="filterBooks">
            <el-option v-for="company in companies" :key="company.id" :label="company.name" :value="company.id"/>
          </el-select>
          <div v-if="canManageBooks" class="book-actions">
            <el-button v-if="activeAccount" @click="configureBook(activeAccount)">编辑账本</el-button>
            <el-button type="primary" :disabled="!companies.length" @click="configureBook()">添加账本</el-button>
          </div>
        </div>
        <div v-if="bookCards.length" class="ledger-cards account-cards">
          <button v-for="(book,index) in bookCards" :key="book.id" type="button" class="ledger-card"
            :data-color="index%5" :class="{'is-selected':book.id===selectedBook}" :aria-pressed="book.id===selectedBook" @click="chooseBook(book.id)">
            <span>{{book.name}}</span>
            <strong v-for="wallet in book.wallets" :key="wallet.id">{{money(wallet.balance,wallet.currency)}}</strong>
            <small>{{companyNames.get(book.company_id)}}</small>
          </button>
        </div>
        <el-empty v-else description="所选企业暂无账本"/>
        <figure v-if="bookCards.length" class="ledger-type-chart">
          <figcaption>按类型统计流水（笔）</figcaption>
          <ul class="ledger-type-columns">
            <li v-for="bar in typeBars" :key="bar.kind" :data-kind="bar.kind" :aria-label="bar.label+' '+bar.count+' 笔'">
              <div class="ledger-type-track">
                <span class="ledger-type-bar" :style="{height:(bar.count/maxTypeCount*100)+'%'}"><span>{{bar.count.toLocaleString('zh-CN')}}</span></span>
              </div>
              <span>{{bar.label}}</span>
            </li>
          </ul>
        </figure>
      </template>
      <template v-else>
        <div v-if="summary.length" class="ledger-cards">
          <div v-for="(item,index) in summary" :key="item.currency+item.category" class="ledger-card" :data-color="index%5">
            <span>{{item.category}} · 净支出</span>
            <strong>{{money(item.net,item.currency)}}</strong>
            <small>支出 {{money(item.expense,item.currency)}} · 收入 {{money(item.income,item.currency)}}</small>
          </div>
        </div>
        <p v-else class="muted ledger-empty-summary">所选期间暂无公共收支统计</p>
      </template>
      <div class="ledger-toolbar">
        <el-select v-if="page==='public'" v-model="publicCompany" placeholder="全部企业" clearable :value-on-clear="null" aria-label="公共支出所属企业" @change="refreshEntries">
          <el-option v-for="company in publicCompanies" :key="company.id" :label="company.name" :value="company.id"/>
        </el-select>
        <el-select v-if="page==='books'" v-model="selectedBook" placeholder="全部账本" clearable :value-on-clear="null" aria-label="筛选账本" @change="refreshEntries">
          <el-option v-for="account in bookCards" :key="account.id" :label="ledgerCompanies.length!==1&&companies.length>1?account.name+' · '+companyNames.get(account.company_id):account.name" :value="account.id"/>
        </el-select>
        <el-select v-model="entryKind" placeholder="全部类型" clearable :value-on-clear="null" aria-label="筛选流水类型" @change="refreshEntries">
          <el-option v-for="(label,kind) in kinds" :key="kind" :label="label" :value="kind"/>
        </el-select>
        <el-input v-model="search.category" class="ledger-search" placeholder="搜索分类" aria-label="搜索分类"
          clearable maxlength="60" @input="scheduleSearch" @clear="refreshEntries" @keyup.enter="refreshEntries"/>
        <el-input v-model="search.payer" class="ledger-search" placeholder="搜索付款方" aria-label="搜索付款方"
          clearable maxlength="120" @input="scheduleSearch" @clear="refreshEntries" @keyup.enter="refreshEntries"/>
        <el-input v-model="search.payee" class="ledger-search" placeholder="搜索收款方" aria-label="搜索收款方"
          clearable maxlength="120" @input="scheduleSearch" @clear="refreshEntries" @keyup.enter="refreshEntries"/>
        <el-date-picker v-model="dates" class="ledger-dates" type="daterange" value-format="YYYY-MM-DD" start-placeholder="开始日期" end-placeholder="结束日期" @change="refreshEntries"/>
        <el-button @click="reload">刷新</el-button>
        <el-button v-if="operable" type="primary" :disabled="!books.length" @click="openEntry">记一笔</el-button>
        <el-button v-if="canReconcile" :disabled="!selectedEntryIds.length" :loading="reconciling"
          @click="reconcileEntries(selectedEntryIds)">批量核算</el-button>
      </div>
      <el-table class="ledger-entries" v-loading="busy" :data="rows" border empty-text="暂无流水" row-key="id"
        :default-sort="{prop:'date',order:dateOrder==='asc'?'ascending':'descending'}"
        @selection-change="selectEntries" @sort-change="sortDates">
        <el-table-column v-if="canReconcile" type="selection" width="44" :selectable="(row:Entry)=>row.reconcilable"/>
        <el-table-column prop="date" label="日期时间" width="166" sortable="custom" :sort-orders="['descending','ascending']">
          <template #default="{row}">{{row.date}}{{row.time?' '+row.time.slice(0,5):''}}</template>
        </el-table-column>
        <el-table-column v-if="page==='public'" label="企业 / 账本" min-width="165">
          <template #default="{row}">{{row.company_name}} / {{row.book_name}}</template>
        </el-table-column>
        <el-table-column label="类型" width="90"><template #default="{row}">{{kinds[row.kind as Kind]}}</template></el-table-column>
        <el-table-column prop="category" label="分类" min-width="125"/>
        <el-table-column label="币种" width="112" align="center">
          <template #default="{row}">{{entryCurrency(row)}}</template>
        </el-table-column>
        <el-table-column label="金额" min-width="145" align="right">
          <template #default="{row}"><span :class="{incoming:incoming(row)||row.kind==='income'}">{{signedAmount(row)}}</span></template>
        </el-table-column>
        <el-table-column label="付款方" min-width="155" show-overflow-tooltip>
          <template #default="{row}">{{(row.kind==='income'?row.counterparty:row.book_name)||'—'}}</template>
        </el-table-column>
        <el-table-column label="收款方" min-width="175" show-overflow-tooltip>
          <template #default="{row}">
            {{(row.to_book_id?row.to_book_name:row.kind==='income'?row.book_name:row.counterparty)||'—'}}
            <el-tag v-if="row.to_book_id&&!row.received_on" size="small" type="warning">在途</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="公共支出" width="95" align="center">
          <template #default="{row}"><el-tag v-if="row.is_public" size="small" type="success">是</el-tag><span v-else>—</span></template>
        </el-table-column>
        <el-table-column label="状态" width="96" align="center">
          <template #default="{row}"><el-tag size="small" :type="row.reconciled_at?'success':'info'">{{row.reconciled_at?'已核算':'待核算'}}</el-tag></template>
        </el-table-column>
        <el-table-column prop="note" label="备注" min-width="145" show-overflow-tooltip/>
        <el-table-column label="操作" min-width="219">
          <template #default="{row}">
            <el-button v-if="row.editable||row.receipts.length" link type="primary" @click="openReceipts(row)">凭证{{row.receipts.length?' ('+row.receipts.length+')':''}}</el-button>
            <el-button v-if="row.editable" link @click="openEntryEdit(row)">编辑</el-button>
            <el-button v-if="canReconcile&&row.reconcilable" link type="primary" :disabled="reconciling" @click="reconcileEntries([row.id])">核算</el-button>
            <el-button v-if="row.editable&&row.kind==='transfer'&&!row.received_on" link type="primary" @click="openArrival(row)">确认到账</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-pagination v-if="total" v-model:current-page="pageNumber" v-model:page-size="pageSize"
        :total="total" :page-sizes="[25,50,100]" layout="total, sizes, prev, pager, next"
        @current-change="loadEntries" @size-change="loadEntries"/>
    </template>
    <template v-else>
      <div class="settings-title"><el-button v-if="session?.is_admin" type="primary" @click="configureCompany()">新增企业</el-button></div>
      <el-table :data="companyProfiles" border empty-text="暂无企业">
        <el-table-column prop="name" label="企业名称" min-width="165"/>
        <el-table-column prop="store" label="绑定店铺" min-width="110"/>
        <el-table-column prop="license_number" label="营业执照号" min-width="160" show-overflow-tooltip/>
        <el-table-column prop="legal_representative" label="法人" min-width="90"/>
        <el-table-column prop="phone" label="手机号" min-width="125"/>
        <el-table-column label="注册资金（元）" min-width="130" align="right">
          <template #default="{row}">{{money(row.registered_capital)}}</template>
        </el-table-column>
        <el-table-column prop="established_on" label="注册时间" min-width="115"/>
        <el-table-column prop="email" label="企业邮箱" min-width="160" show-overflow-tooltip/>
        <el-table-column prop="platform_phone" label="后台绑定手机" min-width="130"/>
        <el-table-column prop="address" label="地址" min-width="150" show-overflow-tooltip/>
        <el-table-column prop="business_scope" label="经营范围" min-width="150" show-overflow-tooltip/>
        <el-table-column label="操作" width="90">
          <template #default="{row}"><el-button link type="primary" @click="configureCompany(row)">{{canConfigure?'编辑':'查看'}}</el-button></template>
        </el-table-column>
      </el-table>
    </template>

    <el-dialog :model-value="settingDialog!==null" :title="(settingDialog==='company'&&!canConfigure?'查看':settingId?'编辑':'新增')+(settingDialog==='company'?'企业':'账本')"
      width="min(480px,94vw)" :close-on-click-modal="false" @close="settingDialog=null">
      <el-form label-position="top" :disabled="settingDialog==='company'&&!canConfigure" @submit.prevent="saveSettings">
        <template v-if="settingDialog==='company'">
          <el-form-item label="企业名称"><el-input v-model="companyForm.name" maxlength="120"/></el-form-item>
          <el-form-item label="绑定店铺">
            <el-select v-model="companyForm.store" placeholder="请选择店铺" filterable>
              <el-option v-for="store in storeOptions" :key="store" :label="store" :value="store"/>
            </el-select>
          </el-form-item>
          <el-form-item label="注册时间"><el-date-picker v-model="companyForm.established_on" type="date" value-format="YYYY-MM-DD"/></el-form-item>
          <el-form-item v-for="field in companyFields" :key="field.key" :label="field.label">
            <el-input v-model="companyForm[field.key]" :maxlength="field.max" :type="field.key==='business_scope'?'textarea':'text'"/>
          </el-form-item>
          <el-form-item label="注册资金（元）"><el-input v-model="companyForm.registered_capital" inputmode="decimal"/></el-form-item>
        </template>
        <template v-else>
          <el-form-item label="所属企业"><el-select v-model="bookForm.company_id" :disabled="bookLocked"><el-option v-for="company in companies" :key="company.id" :label="company.name" :value="company.id"/></el-select></el-form-item>
          <el-form-item label="账本名称"><el-input v-model="bookForm.name" maxlength="120"/></el-form-item>
          <el-form-item label="账号（选填）">
            <el-input v-model="bookForm.account_number" type="password" autocomplete="off" maxlength="100" :disabled="clearAccountNumber"
              :placeholder="configuredAccountHint?'已绑定 '+configuredAccountHint+'，留空保持原账号':'输入银行账户或卡号'"/>
            <el-checkbox v-if="configuredAccountHint" v-model="clearAccountNumber">清除已绑定账号</el-checkbox>
          </el-form-item>
          <div v-for="(balance,index) in bookForm.balances" :key="index" class="balance-form-row">
            <el-form-item label="币种"><el-select v-model="balance.currency" :disabled="balance.existing" filterable allow-create default-first-option>
              <el-option v-for="code in currencies" :key="code" :label="code" :value="code" :disabled="bookForm.balances.some(other=>other!==balance&&other.currency===code)"/>
            </el-select></el-form-item>
            <el-form-item label="期初余额"><el-input v-model="balance.opening_balance" :disabled="balance.used" inputmode="decimal"/></el-form-item>
            <el-button v-if="!balance.existing&&bookForm.balances.length>1" aria-label="移除此币种" @click="bookForm.balances.splice(index,1)">移除</el-button>
          </div>
          <el-button @click="addCurrency()">添加币种</el-button>
        </template>
      </el-form>
      <template #footer><el-button @click="settingDialog=null">取消</el-button><el-button v-if="settingDialog!=='company'||canConfigure" type="primary" :loading="saving" @click="saveSettings">保存</el-button></template>
    </el-dialog>

    <el-dialog v-model="entryDialog" :title="editingEntry?'编辑流水':'记一笔'" width="min(620px,94vw)" :close-on-click-modal="false" :show-close="!saving" :close-on-press-escape="!saving">
      <el-form label-position="top" :disabled="saving||savedEntryId!==null" class="entry-form">
        <el-form-item label="类型">
          <el-select v-model="entryForm.kind" @change="resetDestination"><el-option v-for="(label,key) in kinds" :key="key" :label="label" :value="key"/></el-select>
        </el-form-item>
        <el-form-item :label="moving?'转出账本':'账本'">
          <el-select v-model="entryAccountId" @change="selectEntryAccount"><el-option v-for="account in accounts" :key="account.id" :label="companyNames.get(account.company_id)+' · '+account.name" :value="account.id"/></el-select>
        </el-form-item>
        <el-form-item :label="moving?'转出币种':'币种'">
          <el-select v-model="entryForm.book_id" placeholder="选择币种" :disabled="entryWallets.length===1" @change="resetDestination">
            <el-option v-for="wallet in entryWallets" :key="wallet.id" :label="wallet.currency" :value="wallet.id"/>
          </el-select>
        </el-form-item>
        <el-form-item label="日期"><el-date-picker v-model="entryForm.posted_on" type="date" value-format="YYYY-MM-DD"/></el-form-item>
        <el-form-item label="时间（选填）"><el-time-picker v-model="entryForm.posted_time" format="HH:mm" value-format="HH:mm:ss" placeholder="选择小时和分钟"/></el-form-item>
        <el-form-item :label="moving?'转出金额':'金额'"><el-input v-model="entryForm.amount" inputmode="decimal"/></el-form-item>
        <template v-if="moving">
          <el-form-item label="转入账户及币种"><el-select v-model="entryForm.to_book_id"><el-option v-for="book in destinationBooks" :key="book.id" :label="book.name+' · '+book.currency" :value="book.id"/></el-select></el-form-item>
          <el-form-item v-if="entryForm.kind==='exchange'" label="实际到账金额"><el-input v-model="entryForm.received_amount" inputmode="decimal"/></el-form-item>
          <el-form-item :label="entryForm.kind==='exchange'?'到账日期':'到账日期（留空记在途）'"><el-date-picker v-model="entryForm.received_on" type="date" value-format="YYYY-MM-DD"/></el-form-item>
          <el-form-item label="到账时间（选填）"><el-time-picker v-model="entryForm.received_time" :disabled="!entryForm.received_on" format="HH:mm" value-format="HH:mm:ss" placeholder="选择小时和分钟"/></el-form-item>
        </template>
        <el-form-item v-if="!moving" :label="entryForm.kind==='income'?'付款方（选填）':'收款方（选填）'"><el-input v-model="entryForm.counterparty" maxlength="120"
          :placeholder="entryForm.kind==='income'?'如亚马逊、付款方名称':'如供应商、收款方名称'"/></el-form-item>
        <el-form-item v-if="!moving" label="对方账号（选填）">
          <el-input v-model="counterpartyAccount" type="password" autocomplete="off" maxlength="100" placeholder="保存时识别内部转账"/>
        </el-form-item>
        <el-form-item label="分类"><el-select v-model="entryForm.category" filterable allow-create default-first-option><el-option v-for="category in categories" :key="category" :label="category" :value="category"/></el-select></el-form-item>
        <el-form-item class="entry-wide" label="备注"><el-input v-model="entryForm.note" maxlength="500"/></el-form-item>
        <el-checkbox v-model="entryForm.is_public" class="entry-wide">公共支出</el-checkbox>
      </el-form>
      <div v-if="retainedReceipts.length" class="receipt-images edit-receipt-images">
        <div v-for="(image,index) in retainedReceipts" :key="image.id">
          <el-image :src="image.url" :preview-src-list="retainedReceipts.map(pic=>pic.url)" :initial-index="index" preview-teleported fit="cover" alt="已上传的流水凭证"/>
          <el-button link :disabled="saving||savedEntryId!==null" @click="removeReceiptIds.push(image.id)">移除凭证</el-button>
        </div>
      </div>
      <el-button v-if="removeReceiptIds.length&&savedEntryId===null" link @click="removeReceiptIds=[]">撤销移除</el-button>
      <label class="receipt-picker">添加图片凭证 <input type="file" accept="image/jpeg,image/png,image/webp" multiple :disabled="saving" @change="selectFiles"/> <span class="muted">也可直接粘贴截图（⌘V / Ctrl+V）</span></label>
      <ul v-if="uploadPending.length" class="receipt-files">
        <li v-for="(file,index) in uploadPending" :key="index">{{file.name}} <el-button link :disabled="saving" @click="uploadPending.splice(index,1)">移除</el-button></li>
      </ul>
      <template #footer><el-button :disabled="saving" @click="entryDialog=false">{{savedEntryId?'关闭':'取消'}}</el-button><el-button type="primary" :loading="saving" @click="saveEntry">{{savedEntryId?'重试上传':'保存'}}</el-button></template>
    </el-dialog>

    <el-dialog v-model="receiptDialog" title="图片凭证" width="min(620px,94vw)" :close-on-click-modal="false" :show-close="!saving" :close-on-press-escape="!saving">
      <div v-if="receiptEntry?.receipts.length" class="receipt-images">
        <el-image v-for="(image,index) in receiptEntry.receipts" :key="image.id" :src="image.url"
          :preview-src-list="receiptEntry.receipts.map(pic=>pic.url)" :initial-index="index" preview-teleported fit="cover" alt="流水凭证"/>
      </div>
      <p v-else class="muted">暂无凭证</p>
      <label v-if="receiptEntry?.editable" class="receipt-picker">添加图片凭证 <input type="file" accept="image/jpeg,image/png,image/webp" multiple :disabled="saving" @change="selectFiles"/> <span class="muted">也可直接粘贴截图（⌘V / Ctrl+V）</span></label>
      <ul v-if="uploadPending.length" class="receipt-files">
        <li v-for="(file,index) in uploadPending" :key="index">{{file.name}} <el-button link :disabled="saving" @click="uploadPending.splice(index,1)">移除</el-button></li>
      </ul>
      <template #footer><el-button :disabled="saving" @click="receiptDialog=false">关闭</el-button><el-button v-if="receiptEntry?.editable" type="primary" :disabled="!uploadPending.length" :loading="saving" @click="saveReceipts">上传凭证</el-button></template>
    </el-dialog>

    <el-dialog v-model="arrivalDialog" title="确认转账到账" width="min(420px,94vw)" :close-on-click-modal="false">
      <el-form label-position="top">
        <el-form-item label="实际到账日期"><el-date-picker v-model="arrivalDate" type="date" value-format="YYYY-MM-DD"/></el-form-item>
        <el-form-item label="实际到账时间（选填）"><el-time-picker v-model="arrivalTime" format="HH:mm" value-format="HH:mm:ss" placeholder="选择小时和分钟"/></el-form-item>
      </el-form>
      <template #footer><el-button @click="arrivalDialog=false">取消</el-button><el-button type="primary" :loading="saving" @click="confirmArrival">确认到账</el-button></template>
    </el-dialog>
  </section>
</template>

<style scoped>
.ledger-panel{padding:12px 16px 16px;color:#263833}
.ledger-toolbar,.settings-title{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:14px}
.ledger-toolbar{margin-bottom:10px}
.ledger-entries :deep(.el-table__header th.el-table__cell){height:38px;padding:8px 0}
.ledger-toolbar>.el-select{width:165px}
.ledger-search{width:150px}
.ledger-toolbar :deep(.ledger-dates){flex:0 1 305px;max-width:100%}
.ledger-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,205px),1fr));gap:12px;margin-bottom:16px}
.ledger-card{--accent:#5483c4;--card-bg:#f3f7fc;background:var(--card-bg);color:inherit;border:1px solid #dce7e1;border-left:3px solid var(--accent);border-radius:8px;min-height:108px;padding:14px 18px;display:flex;flex-direction:column;align-items:flex-start;gap:9px;text-align:left;min-width:0}
.account-cards{grid-template-columns:repeat(auto-fill,minmax(min(100%,170px),185px));gap:10px;margin-bottom:12px}
.account-cards .ledger-card{min-height:82px;padding:10px 12px;gap:6px}
.account-cards .ledger-card strong{font-size:17px}
.ledger-type-chart{margin:0 0 14px;padding:10px 14px 7px;max-width:620px;border:1px solid #e3ebe6;border-radius:8px}
.ledger-type-chart figcaption{font-weight:600;font-size:13px}
.ledger-type-columns{list-style:none;margin:14px 0 0;padding:0;display:grid;grid-template-columns:repeat(4,minmax(0,1fr));text-align:center;font-size:12px}
.ledger-type-columns li{--bar:#348674;min-width:0}
.ledger-type-columns li[data-kind=expense]{--bar:#c47f69}
.ledger-type-columns li[data-kind=transfer]{--bar:#658dc0}
.ledger-type-columns li[data-kind=exchange]{--bar:#a38855}
.ledger-type-track{display:flex;align-items:end;justify-content:center;height:62px;border-bottom:1px solid #e1e9e4;margin-bottom:5px}
.ledger-type-bar{position:relative;width:min(34px,60%);background:var(--bar);border-radius:4px 4px 0 0}
.ledger-type-bar span{position:absolute;bottom:calc(100% + 2px);left:50%;transform:translateX(-50%);font-variant-numeric:tabular-nums}
.ledger-card[data-color="1"]{--accent:#d7a543;--card-bg:#fbf8ef}
.ledger-card[data-color="2"]{--accent:#cc777c;--card-bg:#fcf6f6}
.ledger-card[data-color="3"]{--accent:#77ae55;--card-bg:#f4f8ee}
.ledger-card[data-color="4"]{--accent:#2c8879;--card-bg:#f0f7f5}
.ledger-card span,.ledger-card small{color:#60786c}
.ledger-card strong{font-size:clamp(19px,2vw,27px);line-height:1.1;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
button.ledger-card{cursor:pointer;font-family:inherit}
button.ledger-card:hover,button.ledger-card:focus-visible,button.ledger-card.is-selected{outline:1px solid var(--accent);outline-offset:-1px}
.ledger-empty-summary{margin:0 0 14px}
.ledger-panel>.el-pagination{justify-content:flex-end;margin-top:12px;flex-wrap:wrap}
.incoming{color:#227660}
.ledger-card-toolbar .el-select{width:min(320px,100%)}
.book-actions{display:flex;gap:8px;margin-left:auto}
.book-actions .el-button+.el-button{margin-left:0}
.entry-form{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:16px}
.entry-wide{grid-column:1/-1}
.balance-form-row{display:grid;grid-template-columns:minmax(90px,1fr) minmax(90px,1fr) auto;gap:8px;align-items:center}
.balance-form-row>.el-button{margin-top:5px}
.entry-form :deep(.el-select),.entry-form :deep(.el-date-editor){width:100%}
.receipt-picker{display:flex;align-items:center;flex-wrap:wrap;gap:10px;margin-top:12px}
.receipt-files{margin:8px 0;padding-left:20px}
.receipt-images{display:grid;grid-template-columns:repeat(auto-fill,minmax(100px,1fr));gap:8px}
.edit-receipt-images{margin-top:10px}
.receipt-images .el-image{width:100%;height:100px;border:1px solid #dce7e1;border-radius:6px}
@media(max-width:540px){.entry-form{grid-template-columns:1fr}.ledger-panel{padding:10px}}
</style>
