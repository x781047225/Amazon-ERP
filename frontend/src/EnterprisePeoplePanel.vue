<script setup lang="ts">
import {computed, ref, watch} from 'vue'
import PayrollDialog from './PayrollDialog.vue'
import {ElMessage} from 'element-plus'
import {api, can} from './session'

type Page = 'employees'|'attendance'|'contributions'
const departments = ['仓库','办公室','外包'] as const
type Employee = {id:number; computer_number?:string; department?:string; hired_on?:string|null; name:string; company:string; username:string|null}
type Profile = {
  company_id:number|null; user_id:number|null; name:string; gender:string; id_number:string;
  department:string; hired_on:string|null; basic_salary:number|null; bank_card_number:string; bank_name:string; bank_branch:string; phone:string; address:string; email:string
}
type Punch = {employee_id?:number; date:string; check_in:string|null; check_out:string|null; hours:string; overtime_hours:string; absence_hours:string; status:string; note:string}
type InsuranceRates = Record<string,string|null>
type Contributions = {
  insurance_rates?:InsuranceRates|null; insurance_amounts?:InsuranceRates; medical_base?:string|null; unemployment_base?:string|null
  social_tier:string; computer_number:string; employee_id:number|null; month:string; social_base:string; housing_base:string;
  social_employee_rate:string; social_company_rate:string; housing_employee_rate:string; housing_company_rate:string;
  social_employee?:string; social_company?:string; housing_employee?:string; housing_company?:string;
  paid_on:string|null; note:string
}
const props = defineProps<{page:Page}>()
const root = '/enterprise-people'
const allowed = (key:string, action='view')=>can('enterprise-ledger.'+key,action)
const showAttendance = computed(()=>allowed('attendance'))
const showPayslips = computed(()=>allowed('payslips'))
const manage = computed(()=>showAttendance.value || showPayslips.value)
const mode = ref<'attendance'|'self'>(manage.value?'attendance':'self')
const now = new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit'}).format(new Date())
const month = ref(now)
const employeeId = ref<number|null>(null)
const employees = ref<Employee[]>([])
const companies = ref<{id:number; name:string}[]>([])
const users = ref<{id:number; username:string}[]>([])
const punches = ref<Punch[]>([])
const hourColumns = [
  {key:'hours', label:'时长/H'},
  {key:'overtime_hours', label:'加班时长/H'},
  {key:'absence_hours', label:'缺勤/H'},
] as const
const monthlyHours = computed(()=>hourColumns.map(({key,label})=>{
  const total = punches.value.reduce((sum,row)=>sum + Math.round(Number(row[key])*100),0)
  return label+' '+(total/100).toFixed(2)
}).join('　'))
const contributions = ref<Contributions[]>([])
const payslips = ref<number[]>([])
const selfPayslip = ref(false)
const linked = ref(true)
const busy = ref(false)
const saving = ref(false)
const error = ref('')
const dialog = ref<'employee'|'contribution'|''>('')
const editing = ref<number|null>(null)
const attendanceInput = ref<HTMLInputElement|null>(null)
const selectedFile = ref<File|null>(null)
const fileKey = ref(0)
const lookup = computed(()=>new Map(employees.value.map(e=>[e.id,e.name])))
const attendanceName = computed(()=>employeeId.value===null?'全部员工':lookup.value.get(employeeId.value)??('#'+employeeId.value))
const status = computed(()=>employeeId.value!==null && payslips.value.includes(employeeId.value))
const writing = computed(()=>allowed(props.page,'operate'))
const profile = ref<Profile>(blankProfile())
const contribution = ref<Contributions>(blankContribution())
const search = ref('')
const filteredEmployees = computed(()=>employees.value.filter(e=>
  [String(e.id),e.name,e.company,e.department??'',e.username??''].some(s=>s.toLowerCase().includes(search.value.trim().toLowerCase()))))
const defaults = ref<Record<string, InsuranceRates>>({})
const insuranceTypes = [
  {id:'pension',label:'基本养老保险',personal:true},
  {id:'medical',label:'基本医疗保险',personal:true},
  {id:'unemployment',label:'失业保险',personal:true},
  {id:'maternity',label:'生育保险',personal:false},
  {id:'injury',label:'工伤保险',personal:false},
]
function changeTier(){
  const data=contribution.value
  if(!data.insurance_rates)return
  const preset=defaults.value[data.social_tier||'']
  if(!preset)return
  data.insurance_rates.medical_employee=preset.medical_employee
  data.insurance_rates.medical_company=preset.medical_company
}
function useBreakdown(){
  const data=contribution.value
  data.insurance_rates={...defaults.value[data.social_tier||'']}
  data.social_employee_rate=data.social_company_rate=''
}
function contributionCents(baseInput:string, rateInput:string|null){
  const base=String(baseInput??'').trim()
  const rate=String(rateInput??'').trim()
  if(!/^\d{1,10}(?:\.\d{1,2})?$/.test(base)||!/^\d{1,3}(?:\.\d{1,4})?$/.test(rate)||Number(rate)>100)return null
  return (BigInt(Math.round(Number(base)*100))*BigInt(Math.round(Number(rate)*10000))+500000n)/1000000n
}
const housing=computed(()=>{
  const {housing_base,housing_employee_rate,housing_company_rate}=contribution.value
  const employee=contributionCents(housing_base,housing_employee_rate)
  const company=contributionCents(housing_base,housing_company_rate)
  const format=(cents:bigint|null)=>cents===null?'—':(Number(cents)/100).toFixed(2)
  return {
    employee:format(employee), company:format(company),
    total:format(employee===null||company===null?null:employee+company),
  }
})
const breakdown=computed(()=>{
  const data=contribution.value
  const rates=data.insurance_rates
  if(!rates)return {}
  const amounts:Record<string,string>={}
  for(const side of ['employee','company']){
    let total=0n, complete=true
    for(const item of insuranceTypes){
      if(!item.personal && side==='employee')continue
      const key=item.id+'_'+side
      let base=data.social_base
      if(['medical','maternity'].includes(item.id))base=data.medical_base?.trim() || base
      if(item.id==='unemployment')base=data.unemployment_base?.trim() || base
      const cents=contributionCents(base,rates[key])
      if(cents===null){
        complete=false
        continue
      }
      amounts[key]=(Number(cents)/100).toFixed(2)
      total+=cents
    }
    if(complete)amounts[side]=(Number(total)/100).toFixed(2)
  }
  return amounts
})
const contributionFields = [
  {key:'social_base', label:'社保缴费基数'}, {key:'housing_base', label:'公积金缴存基数'},
  {key:'social_employee_rate', label:'社保个人比例（%）'}, {key:'social_company_rate', label:'社保单位比例（%）'},
  {key:'housing_employee_rate', label:'公积金个人比例（%）'}, {key:'housing_company_rate', label:'公积金单位比例（%）'},
] as const
const profileFields = [
  {key:'id_number', label:'身份证号', private:true},
  {key:'bank_card_number', label:'银行卡号', private:true},
  {key:'bank_name', label:'银行'}, {key:'bank_branch', label:'支行'},
  {key:'phone', label:'手机'}, {key:'email', label:'邮箱'}, {key:'address', label:'地址'},
] as const

function blankProfile():Profile{
  return {company_id:null,user_id:null,name:'',gender:'',department:'',hired_on:null,id_number:'',basic_salary:null,bank_card_number:'',bank_name:'',bank_branch:'',phone:'',address:'',email:''}
}
function blankContribution():Contributions{
  return {social_tier:'',computer_number:'',employee_id:null,month:month.value,social_base:'',housing_base:'',social_employee_rate:'',
    social_company_rate:'',housing_employee_rate:'',housing_company_rate:'',paid_on:null,note:''}
}
function message(cause:unknown){return cause instanceof Error?cause.message:'操作失败，请重试'}
let request = 0
async function reload(){
  const current=++request
  const period=month.value
  const id=employeeId.value
  const tab=mode.value
  error.value=''
  busy.value=true
  try{
    if(props.page==='employees'){
      const result=await api(root+'/employees')
      if(current===request)employees.value=result
    }else if(props.page==='contributions'){
      if(!period)return
      const [staff,results,presets]=await Promise.all([
        api(root+'/contributions/employees'),api(root+'/contributions?month='+period),api(root+'/contributions/rates'),
      ])
      if(current===request){employees.value=staff;contributions.value=results;defaults.value=presets}
    }else if(tab==='self'){
      punches.value=[]
      if(!period)return
      const result=await api(root+'/self?month='+period)
      if(current===request){linked.value=result.linked;punches.value=result.rows;selfPayslip.value=result.payslip}
    }else{
      if(!period)return
      punches.value=[]
      payslips.value=[]
      const [staff,results,available]=await Promise.all([
        api(root+(showAttendance.value?'/attendance':'/payslips')+'/employees'),
        !showAttendance.value?[]:api(root+'/attendance?month='+period+(id===null?'':'&employee_id='+id)),
        showPayslips.value?api(root+'/payslips?month='+period):[],

      ])
      if(current===request){
        employees.value=staff
        payslips.value=available
        punches.value=results
      }
    }
  }catch(cause){if(current===request)error.value=message(cause)}
  finally{if(current===request)busy.value=false}
}
function resetFile(){selectedFile.value=null;fileKey.value++}
function changeMode(){employeeId.value=null;resetFile()}
watch([mode,month,employeeId],reload,{immediate:true})
watch(month,resetFile)
async function save(action:()=>Promise<void>){
  if(saving.value)return
  saving.value=true
  try{await action()}catch(cause){ElMessage.error(message(cause))}
  finally{saving.value=false}
}
async function openProfile(id?:number){
  await save(async()=>{
    const [options,data]=await Promise.all([
      api(root+'/employees/companies'), id===undefined?Promise.resolve(blankProfile()):api(root+'/employees/'+id),
    ])
    companies.value=options
    const {id: _, ...fields}=data
    profile.value={...blankProfile(),...fields}
    editing.value=id??null
    users.value=profile.value.company_id?await api(root+'/employees/options?company_id='+profile.value.company_id):[]
    dialog.value='employee'
  })
}
async function changeCompany(){
  profile.value.user_id=null
  users.value=[]
  const companyId=profile.value.company_id
  if(companyId===null)return
  await save(async()=>{
    const result=await api(root+'/employees/options?company_id='+companyId)
    if(companyId===profile.value.company_id)users.value=result
  })
}
function saveProfile(){
  if(!profile.value.name.trim()||!profile.value.company_id){ElMessage.warning('请填写姓名并选择所属企业');return}
  void save(async()=>{
    await api(root+'/employees'+(editing.value===null?'':'/'+editing.value),profile.value)
    dialog.value='';ElMessage.success('员工档案已保存');await reload()
  })
}
function pickFile(event:Event){selectedFile.value=(event.target as HTMLInputElement).files?.[0]??null}
async function documentRequest(path:string, file?:File){
  const response=await fetch('/api'+root+path,{
    method:file?'POST':'GET', body:file, headers:{'X-ERP-Client':'web'},
  })
  if(!response.ok){
    const data=await response.json().catch(()=>({}))
    throw new Error(data.detail||'文件操作失败，请重试')
  }
  return response
}
function sendFile(){
  const file=selectedFile.value
  if(!file||!month.value)return
  const form=file.name.split('.').at(-1)?.toLowerCase()
  if(form!=='csv'&&form!=='xlsx'){ElMessage.warning('请选择 CSV 或 XLSX 文件');return}
  const path='/attendance/import?month='+month.value+'&form='+form
  void save(async()=>{
    const result=await (await documentRequest(path,file)).json()
    ElMessage.success('已导入 '+result.count+' 条考勤记录')
    resetFile();await reload()
  })
}
function download(path:string,name:string){
  void save(async()=>{
    const blob=await (await documentRequest(path)).blob()
    const url=URL.createObjectURL(blob)
    const element=document.createElement('a')
    element.href=url;element.download=name;element.click()
    window.setTimeout(()=>URL.revokeObjectURL(url),5000)
  })
}
function openContribution(row?:Contributions){
  const draft = blankContribution()
  if(row){
    Object.assign(draft,row)
    for(const {key} of contributionFields)draft[key]=row[key]??''
  }else{
    draft.housing_employee_rate='8'
    draft.housing_company_rate='8'
    // 深圳 2026 年各险种下限按缴费所属月生效，避免补录时套用当前月份。
    if(draft.month.startsWith('2026-')){
      draft.social_base=draft.month<'2026-07'?'5510':'5521'
      draft.medical_base='6727'
      draft.unemployment_base=draft.month<'2026-09'?'2520':'2700'
    }
  }
  if(row?.insurance_rates)draft.insurance_rates={...row.insurance_rates}
  contribution.value=draft
  if(!row||(!row.insurance_rates && !row.social_employee_rate && !row.social_company_rate))useBreakdown()
  dialog.value='contribution'
}
function saveContribution(){
  const {social_employee,social_company,housing_employee,housing_company,insurance_amounts,...body}=contribution.value
  if(!body.employee_id){
    ElMessage.warning('请选择员工');return
  }
  void save(async()=>{
    await api(root+'/contributions',{...body,paid_on:body.paid_on||null})
    dialog.value='';ElMessage.success('社保公积金记录已保存');await reload()
  })
}
</script>

<template>
  <div v-loading="busy" class="enterprise-people">
    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon/>
    <template v-if="page==='employees'">
      <div class="people-tools">
        <el-input v-model="search" placeholder="搜索姓名、账号、企业、部门或员工编号" aria-label="搜索员工" clearable/>
        <el-button v-if="writing" type="primary" @click="openProfile()">新增员工</el-button>
      </div>
      <el-table :data="filteredEmployees" border row-key="id" empty-text="暂无员工">
        <el-table-column prop="id" label="员工编号" width="100"/>
        <el-table-column prop="name" label="姓名" min-width="100"/>
        <el-table-column prop="department" label="部门" width="110"/>
        <el-table-column prop="hired_on" label="入职时间" width="125"/>
        <el-table-column prop="company" label="所属企业" min-width="180"/>
        <el-table-column label="系统账号" min-width="130"><template #default="{row}">{{row.username||'未绑定'}}</template></el-table-column>
        <el-table-column label="操作" width="100">
          <template #default="{row}"><el-button link type="primary" @click="openProfile(row.id)">{{writing?'编辑':'查看'}}</el-button></template>
        </el-table-column>
      </el-table>
    </template>

    <template v-else-if="page==='attendance'">
      <div v-if="manage && allowed('self')" class="people-tools">
        <el-radio-group v-model="mode" @change="changeMode">
          <el-radio-button value="attendance">考勤管理</el-radio-button>
          <el-radio-button v-if="allowed('self')" value="self">我的考勤与工资条</el-radio-button>
        </el-radio-group>
      </div>
      <div class="people-tools">
        <el-date-picker v-model="month" type="month" value-format="YYYY-MM" :clearable="false" aria-label="选择月份"/>
        <el-select v-if="mode!=='self'" v-model="employeeId" filterable clearable :value-on-clear="null" :placeholder="showAttendance?'全部员工':'选择员工'" aria-label="选择员工">
          <el-option v-for="person in employees" :key="person.id" :value="person.id" :label="person.name+' · '+person.company+' · #'+person.id"/>
        </el-select>
        <el-button v-if="mode==='self'" :disabled="!selfPayslip||saving" @click="download('/self/payslip?month='+month,'工资条-'+month+'.pdf')">下载我的工资条</el-button>
        <PayrollDialog v-if="mode==='attendance' && allowed('payslips','operate') && employeeId!==null"
          :key="month+'-'+employeeId" :employee-id="employeeId" :month="month" :published="status" :disabled="busy||saving" @published="reload"/>
        <el-button v-if="mode==='attendance' && showPayslips && status" :disabled="saving" @click="download('/payslips/download?month='+month+'&employee_id='+employeeId,'工资条-'+month+'.pdf')">下载工资条</el-button>
        <el-button v-if="mode==='attendance'&&allowed('attendance','operate')" @click="download('/attendance/template','考勤导入模板.csv')">下载考勤模板</el-button>
        <template v-if="mode==='attendance' && allowed('attendance','operate')">
          <input ref="attendanceInput" :key="fileKey" hidden type="file" accept=".csv,.xlsx" aria-label="选择考勤文件" @change="pickFile">
          <el-button :type="selectedFile?'default':'primary'" :disabled="saving" @click="attendanceInput?.click()">
            {{selectedFile?'重新选择文件':'上传考勤记录'}}
          </el-button>
        </template>
      </div>
      <div v-if="mode==='attendance'&&allowed('attendance','operate')" class="people-tools">
        <template v-if="selectedFile">
          <span class="people-hint">{{selectedFile.name}}</span>
          <el-button type="primary" :loading="saving" @click="sendFile">确认导入 {{month}}</el-button>
          <el-button :disabled="saving" @click="resetFile">取消</el-button>
        </template>
        <span class="people-hint">按模板上传 CSV 或 XLSX，最多 4 MB。可一次导入多名员工，同一员工同一天的记录会被更新。</span>
      </div>
      <p v-if="mode==='attendance' && allowed('attendance','operate')" class="people-hint">
        弹性上班 08:00–10:00，默认午休 2 小时。下午早于 14:00 返岗，按提前分钟数缩短午休并提前下班，最多 30 分钟。未填下午上班时间或 14:00 后返岗不调整。缺少首末卡时默认 8 小时。少于 8 小时计缺勤，每天满 9 小时计加班 1 小时，之后每满 30 分钟加计 0.5 小时，不足半小时不计。三列均可手填覆盖，全天缺勤请填时长 0。
      </p>
      <p v-if="mode==='attendance' && showPayslips && !employeeId" class="people-hint">选择员工后可查看当月工资条。</p>
      <el-empty v-if="mode==='self'&&!linked" description="系统账号尚未绑定员工，请联系管理员"/>
      <el-table v-else-if="mode==='self'||showAttendance" :data="punches" border v-loading="busy" empty-text="该月暂无考勤记录">
        <el-table-column v-if="mode==='attendance'" fixed="left" label="姓名" width="110" show-overflow-tooltip>
          <template #default="{row}">{{row.employee_id==null?attendanceName:lookup.get(row.employee_id)??("#"+row.employee_id)}}</template>
        </el-table-column>
        <el-table-column prop="date" label="日期" width="125"/>
        <el-table-column label="上班时间" width="110"><template #default="{row}">{{row.check_in||'—'}}</template></el-table-column>
        <el-table-column label="上午下班" width="105"><template #default="{row}">{{row.lunch_out||'—'}}</template></el-table-column>
        <el-table-column label="下午上班" width="105"><template #default="{row}">{{row.lunch_in||'—'}}</template></el-table-column>
        <el-table-column prop="expected_out" label="应下班时间" width="110"/>
        <el-table-column label="下班时间" width="110"><template #default="{row}">{{row.check_out||'—'}}</template></el-table-column>
        <el-table-column v-for="col in hourColumns" :key="col.key" :prop="col.key" :label="col.label" align="right" min-width="108"/>
        <el-table-column prop="shift_result" label="弹性考勤" min-width="130"/>
        <el-table-column prop="status" label="导入状态" width="115"/>
        <el-table-column prop="note" label="备注" min-width="170"/>
      </el-table>
      <p v-if="punches.length && !busy && !error" class="monthly-hours"><span v-if="mode==='attendance'">{{attendanceName}}　</span>本月合计　{{monthlyHours}}</p>
    </template>

    <template v-else>
      <div class="people-tools">
        <el-date-picker v-model="month" type="month" value-format="YYYY-MM" :clearable="false" aria-label="选择月份"/>
        <el-button v-if="writing" type="primary" :disabled="busy || !defaults['']" @click="openContribution()">新增缴纳记录</el-button>
      </div>
      <el-table :data="contributions" border row-key="employee_id" empty-text="该月暂无社保公积金记录">
        <el-table-column label="员工" min-width="120"><template #default="{row}">{{lookup.get(row.employee_id)}}</template></el-table-column>
        <el-table-column prop="social_tier" label="社保档次" min-width="115"/>
        <el-table-column prop="computer_number" label="电脑号" min-width="120" show-overflow-tooltip/>
        <el-table-column prop="social_employee" label="社保个人" min-width="100"/>
        <el-table-column prop="social_company" label="社保单位" min-width="100"/>
        <el-table-column prop="housing_employee" label="公积金个人" min-width="110"/>
        <el-table-column prop="housing_company" label="公积金单位" min-width="110"/>
        <el-table-column label="缴纳状态" width="100"><template #default="{row}">{{row.paid_on?'已缴纳':'待缴纳'}}</template></el-table-column>
        <el-table-column prop="paid_on" label="实际缴纳日期" width="130"/>
        <el-table-column label="操作" width="100">
          <template #default="{row}"><el-button link type="primary" @click="openContribution(row)">{{writing?'编辑':'查看'}}</el-button></template>
        </el-table-column>
      </el-table>
    </template>

    <el-dialog :model-value="dialog==='employee'" :title="editing===null?'新增员工':'员工档案'" width="min(680px, 95vw)" @close="dialog=''">
      <el-form label-position="top" class="people-form" :disabled="!writing">
        <el-form-item label="姓名" required><el-input v-model="profile.name" maxlength="100"/></el-form-item>
        <el-form-item label="所属企业" required>
          <el-select v-model="profile.company_id" :disabled="editing!==null" @change="changeCompany">
            <el-option v-for="c in companies" :key="c.id" :value="c.id" :label="c.name"/>
          </el-select>
        </el-form-item>
        <el-form-item label="绑定系统账号">
          <el-select v-model="profile.user_id" filterable clearable :value-on-clear="null" :disabled="profile.company_id===null">
            <el-option v-for="u in users" :key="u.id" :value="u.id" :label="u.username"/>
          </el-select>
        </el-form-item>
        <el-form-item label="性别">
          <el-select v-model="profile.gender"><el-option v-for="g in ['','男','女','其他']" :key="g" :label="g||'未填写'" :value="g"/></el-select>
        </el-form-item>
        <el-form-item label="部门">
          <el-select v-model="profile.department" clearable :value-on-clear="''" placeholder="选择部门">
            <el-option v-for="department in departments" :key="department" :label="department" :value="department"/>
          </el-select>
        </el-form-item>
        <el-form-item label="入职时间"><el-date-picker v-model="profile.hired_on" type="date" value-format="YYYY-MM-DD" placeholder="选择入职日期"/></el-form-item>
        <el-form-item label="基本薪资（元）"><el-input-number v-model="profile.basic_salary" :min="0" :precision="2" :controls="false"/></el-form-item>
        <el-form-item v-for="field in profileFields" :key="field.key" :label="field.label">
          <el-input v-model="profile[field.key]" :type="'private' in field?'password':'text'" :show-password="'private' in field" autocomplete="off"/>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialog=''">关闭</el-button>
        <el-button v-if="writing" type="primary" :loading="saving" @click="saveProfile">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog :model-value="dialog==='contribution'" title="社保公积金缴纳记录" width="min(820px, 95vw)" top="5vh" @close="dialog=''">
      <el-form label-position="top" class="people-form" :disabled="!writing">
        <el-form-item label="员工" required>
          <el-select v-model="contribution.employee_id" filterable
            @change="contribution.computer_number=employees.find(e=>e.id===contribution.employee_id)?.computer_number??''" :disabled="contribution.social_employee!==undefined">
            <el-option v-for="person in employees" :key="person.id" :value="person.id" :label="person.name+' · '+person.company"/>
          </el-select>
        </el-form-item>
        <el-form-item label="所属月份"><el-input :model-value="contribution.month" disabled/></el-form-item>
        <el-form-item label="社保档次">
          <el-select v-model="contribution.social_tier" @change="changeTier" clearable :value-on-clear="''" placeholder="选择社保档次">
            <el-option v-for="tier in ['深户一档','非深户一档','非深户二档']" :key="tier" :label="tier" :value="tier"/>
          </el-select>
        </el-form-item>
        <el-form-item label="电脑号（选填）"><el-input v-model="contribution.computer_number" maxlength="60" autocomplete="off" clearable/></el-form-item>
        <el-form-item label="社保缴费基数"><el-input v-model="contribution.social_base" inputmode="decimal" placeholder="选填"/></el-form-item>
        <template v-if="contribution.insurance_rates">
          <el-form-item label="医保及生育缴费基数"><el-input v-model="contribution.medical_base" inputmode="decimal" placeholder="默认使用社保缴费基数"/></el-form-item>
          <el-form-item label="失业保险缴费基数"><el-input v-model="contribution.unemployment_base" inputmode="decimal" placeholder="默认使用社保缴费基数"/></el-form-item>
          <div class="insurance">
            <table>
              <thead><tr><th>险种</th><th>个人比例（%）</th><th>个人（元）</th><th>单位比例（%）</th><th>单位（元）</th></tr></thead>
              <tbody>
                <tr v-for="item in insuranceTypes" :key="item.id">
                  <td>{{item.label}}</td>
                  <td><el-input v-if="item.personal" v-model="contribution.insurance_rates[item.id+'_employee']" :aria-label="item.label+'个人比例'" inputmode="decimal" placeholder="选填"/><span v-else>—</span></td>
                  <td>{{breakdown[item.id+'_employee']??'—'}}</td>
                  <td><el-input v-model="contribution.insurance_rates[item.id+'_company']" :aria-label="item.label+'单位比例'" inputmode="decimal" placeholder="选填"/></td>
                  <td>{{breakdown[item.id+'_company']??'—'}}</td>
                </tr>
              </tbody>
              <tfoot><tr><th>社保合计</th><td></td><th>{{breakdown.employee??'—'}}</th><td></td><th>{{breakdown.company??'—'}}</th></tr></tfoot>
            </table>
            <p class="people-hint">请按实际缴费工资核对基数。选择档次会更新医保比例，未填全的部分不合计，无需缴纳请填 0。</p>
          </div>
        </template>
        <template v-else>
          <el-form-item label="历史合计比例"><el-button @click="useBreakdown">切换到五险明细并重算</el-button></el-form-item>
          <el-form-item v-for="field in contributionFields.slice(2,4)" :key="field.key" :label="field.label"><el-input v-model="contribution[field.key]" inputmode="decimal"/></el-form-item>
        </template>
        <el-form-item label="公积金缴存基数" style="grid-column:1/-1"><el-input v-model="contribution.housing_base" inputmode="decimal" placeholder="选填"/></el-form-item>
        <div class="insurance">
          <table aria-label="公积金缴存明细">
            <thead><tr><th>项目</th><th>个人比例（%）</th><th>个人（元）</th><th>单位比例（%）</th><th>单位（元）</th></tr></thead>
            <tbody><tr>
              <td>住房公积金</td>
              <td><el-input v-model="contribution.housing_employee_rate" aria-label="公积金个人比例（%）" inputmode="decimal" placeholder="选填"/></td>
              <td>{{housing.employee}}</td>
              <td><el-input v-model="contribution.housing_company_rate" aria-label="公积金单位比例（%）" inputmode="decimal" placeholder="选填"/></td>
              <td>{{housing.company}}</td>
            </tr></tbody>
            <tfoot aria-live="polite"><tr><th colspan="4">公积金合计（元）</th><th>{{housing.total}}</th></tr></tfoot>
          </table>
        </div>
        <el-form-item label="实际缴纳日期"><el-date-picker v-model="contribution.paid_on" value-format="YYYY-MM-DD"/></el-form-item>
        <el-form-item label="备注"><el-input v-model="contribution.note" maxlength="300"/></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialog=''">关闭</el-button>
        <el-button v-if="writing" type="primary" :loading="saving" @click="saveContribution">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.insurance {grid-column:1/-1;overflow-x:auto;min-width:0}
.insurance table {width:100%;min-width:575px;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
.insurance th,.insurance td {text-align:right;padding:5px 8px;border-bottom:1px solid var(--el-border-color-lighter)}
.insurance tr>:first-child {text-align:left}
.insurance th {background:var(--el-fill-color-light);padding-block:9px}
.insurance .el-input {width:96px}
.insurance tfoot th {color:var(--el-color-primary)}

.enterprise-people .el-alert { margin-bottom: 12px; }
.people-tools { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.people-tools .el-input, .people-tools .el-select { width: min(300px, 100%); }
.people-tools .el-button + .el-button { margin-left: 0; }
.monthly-hours { font-size: 13px; font-weight: 600; font-variant-numeric: tabular-nums; }
.people-hint { color: var(--el-text-color-secondary); font-size: 13px; }
.people-form { display: grid; grid-template-columns: repeat(2, minmax(0,1fr)); gap: 0 16px; }
.people-form :deep(.el-select), .people-form :deep(.el-date-editor), .people-form :deep(.el-input-number) { width: 100%; }
@media (max-width: 600px) { .people-form { grid-template-columns: 1fr; } }
</style>
