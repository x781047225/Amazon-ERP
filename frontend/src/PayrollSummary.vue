<script setup lang="ts">
import {computed,ref,watch} from 'vue'
import {ElMessage,ElMessageBox} from 'element-plus'
import {api,can} from './session'
import PayrollDialog from './PayrollDialog.vue'

const columns = [
  ['salary','基本工资'],['overtime','加班工资'],['heat','高温补贴'],['peak','旺季补贴'],
  ['bonus','全勤奖'],['holiday','节日补贴'],['other','其他补贴'],['absence','考勤扣款'],
  ['gross','应发工资'],['pension','养老保险'],['medical','医疗保险'],['unemployment','失业保险'],
  ['social','个人社保合计'],['housing','公积金'],['other_deduction','其他扣款'],['tax','个税'],
] as const
type Row = Partial<Record<typeof columns[number][0]|'net',string|null>> & {
  employee_id:number; employee:string; company_id:number; company:string; department:string
  month:string; status:string; revision?:string; full?:boolean; days:number; missing?:string[]; warning?:string
  overtime_hours:string; absence_hours:string
}
const month=ref(new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit'}).format(new Date()))
const rows=ref<Row[]>([]), busy=ref(false), error=ref('')
const company=ref<number>(), department=ref(''), search=ref('')
const companies=computed(()=>Array.from(new Map(rows.value.map(r=>[r.company_id,r.company]))))
const filtered=computed(()=>rows.value.filter(r=>(!company.value||r.company_id===company.value)
  && (!department.value||r.department===department.value)&&r.employee.toLowerCase().includes(search.value.trim().toLowerCase())))
const calculated=computed(()=>filtered.value.filter(r=>r.net!=null && r.gross!=null))
const format=(v?:string|null)=>v==null?'—':Number(v).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2})
function total(key:'net'|'gross'){
  return format(String(calculated.value.reduce((sum,r)=>sum+Math.round(Number(r[key])*100),0)/100))
}
let request=0
async function load(){
  const id=++request
  busy.value=true
  error.value=''
  rows.value=[]
  try{
    const result=await api('/enterprise-people/payslips/summary?month='+month.value)
    if(id===request)rows.value=result
  }catch(e){
    if(id===request)error.value=e instanceof Error?e.message:'薪酬加载失败'
  }finally{if(id===request)busy.value=false}
}
watch(month,()=>{company.value=undefined;void load()},{immediate:true})
async function withdraw(row:Row){
  if(!row.revision||busy.value)return
  try{
    await ElMessageBox.confirm(
      `撤回 ${row.company} · ${row.employee} 的 ${row.month} 工资条？录入项将保留为草稿，员工将无法继续下载。已下载的文件无法收回。`,
      '撤回工资条',{confirmButtonText:'确认撤回',cancelButtonText:'取消',type:'warning'})
  }catch{return}
  busy.value=true
  try{
    await api('/enterprise-people/payslips/withdraw?'+new URLSearchParams({
      employee_id:String(row.employee_id),month:row.month,revision:row.revision
    }),{})
    ElMessage.success('已撤回为草稿')
    await load()
  }catch(e){ElMessage.error(e instanceof Error?e.message:'撤回失败')}
  finally{busy.value=false}
}
function note(r:Row){
  if(r.warning)return r.warning
  if(r.missing?.length)return '缺少'+r.missing.join('、')
  if(r.social!=null && r.pension==null)return '历史社保仅有合计'
  return ''
}
</script>

<template>
  <div class="pay-summary">
    <div class="filters">
      <el-date-picker v-model="month" type="month" value-format="YYYY-MM" :clearable="false" aria-label="薪酬月份"/>
      <el-select v-model="company" clearable filterable placeholder="全部公司" style="width:250px">
        <el-option v-for="[id,name] in companies" :key="id" :value="id" :label="name"/>
      </el-select>
      <el-select v-model="department" clearable placeholder="全部部门" style="width:130px">
        <el-option v-for="d in ['仓库','办公室','外包']" :key="d" :value="d" :label="d"/>
      </el-select>
      <el-input v-model="search" clearable placeholder="搜索姓名" style="width:160px"/>
      <el-button :loading="busy" @click="load">刷新</el-button>
    </div>
    <el-alert v-if="error" type="error" :closable="false" :title="error"/>
    <div class="totals">
      <span>已计算 {{calculated.length}} / {{filtered.length}} 人（含草稿）</span>
      <span>应发合计　<strong>¥ {{total('gross')}}</strong></span>
      <span>实发合计　<strong>¥ {{total('net')}}</strong></span>
    </div>
    <el-table :data="filtered" v-loading="busy" border row-key="employee_id" max-height="65vh" empty-text="该月暂无符合条件的员工">
      <el-table-column fixed prop="employee" label="姓名" width="108"/>
      <el-table-column prop="company" label="公司" width="212" show-overflow-tooltip/>
      <el-table-column prop="department" label="部门" width="85"/>
      <el-table-column prop="month" label="月份" width="100"/>
      <el-table-column label="状态" width="175">
        <template #default="{row}">{{row.status}}<small v-if="note(row)">{{note(row)}}</small></template>
      </el-table-column>
      <el-table-column label="全勤" width="100">
        <template #default="{row}">{{!row.days?'无考勤':row.full==null?'待核对':row.full?'是':'否'}}</template>
      </el-table-column>
      <el-table-column prop="actual_hours" label="出勤/H" width="94" align="right"/>
      <el-table-column prop="late_count" label="迟到次数" width="96" align="right"/>
      <el-table-column prop="overtime_hours" label="加班/H" width="94" align="right"/>
      <el-table-column prop="absence_hours" label="缺勤/H" width="94" align="right"/>
      <el-table-column v-for="[key,label] in columns" :key="key" :prop="key" :label="label" width="124" align="right">
        <template #default="{row}">{{format(row[key])}}</template>
      </el-table-column>
      <el-table-column fixed="right" label="实发金额" width="132" align="right">
        <template #default="{row}"><strong>{{format(row.net)}}</strong></template>
      </el-table-column>
      <el-table-column v-if="can('enterprise-ledger.payslips','operate')" fixed="right" label="操作" width="190">
        <template #default="{row}">
          <PayrollDialog :key="row.employee_id+'-'+month" summary :month="month" :employee-id="row.employee_id"
            :published="['已发布','历史工资条'].includes(row.status)" :disabled="busy" @published="load"/>
          <el-button v-if="row.status==='已发布' && row.revision" link type="danger" :disabled="busy" @click="withdraw(row)">撤回</el-button>
        </template>
      </el-table-column>
    </el-table>
    <p>社保与公积金只列个人部分。应出勤按周日单休、扣除法定节假日计算，每天 8 小时，可手动调整。草稿随原始记录更新，已发布金额保留发布时的结果。</p>
  </div>
</template>

<style scoped>
.pay-summary{min-width:0;font-variant-numeric:tabular-nums}
.filters,.totals{display:flex;align-items:center;flex-wrap:wrap;gap:10px;margin:12px 0}
.totals{padding:14px 16px;gap:30px;background:var(--el-color-primary-light-9);border-radius:8px;font-size:14px}
strong{color:var(--el-color-primary)}
.totals strong{font-size:18px}
small{display:block;color:var(--el-color-warning-dark-2)}
p{color:var(--el-text-color-secondary);font-size:13px}
</style>
