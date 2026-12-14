<script setup lang="ts">
import {computed,ref} from 'vue'
import {ElMessage} from 'element-plus'
import {api} from './session'

const props=defineProps<{employeeId:number;month:string;published:boolean;disabled:boolean;summary?:boolean}>()
const emit=defineEmits<{published:[]}>()
const root='/enterprise-people/payslips/'
const query=()=>'?month='+props.month+'&employee_id='+props.employeeId
const visible=ref(false), busy=ref(false)
const source=ref<any>(null), result=ref<any>(null)
const inputs=ref<Record<string,string>>({})
const confirmed=ref(false)
const statement=computed(()=>result.value??source.value)
const wageFields=[
  ['expected_hours','当月应出勤小时数'],['overtime_hours_override','加班时长（小时）'],['overtime_rate','加班单价（元/小时）'],
  ['overtime_pay_override','加班补贴（元）'],['absence_override','缺勤扣款（元）'],
  ['peak','旺季补贴'],['heat','高温补贴'],['holiday','节日补贴'],['other','其他补贴'],
  ['attendance_bonus','全勤奖标准'],['other_deduction','其他扣款（税后）'],
] as const
const hoursKey='overtime_hours_override', payKey='overtime_pay_override', absenceKey='absence_override'
const overrideKeys=[hoursKey,payKey,absenceKey]
const hours=computed(()=>inputs.value[hoursKey] || source.value.overtime_hours)
// Use integer hundredths and round half up like the payroll calculation.
function amount(a:string,b:string,divisor:string){
  const [x,y,d]=[a,b,divisor].map(v=>Math.round(Number(v)*100))
  if(!Number.isSafeInteger(x*y)||!d||x<0||y<0||d<0)return ''
  return (Math.round(x*y/d)/100).toFixed(2)
}
function fieldValue(key:string){
  const v=inputs.value
  if(key===hoursKey)return hours.value
  if(key===payKey)return v[key] || amount(hours.value,v.overtime_rate,'1')
  if(key===absenceKey){
    if(v[key])return v[key]
    if(Number(source.value.absence_hours)===0)return '0.00'
    if(source.value.salary==null)return '缺少基本薪资'
    return amount(source.value.salary,source.value.absence_hours,v.expected_hours)||'待填应出勤小时数'
  }
  return v[key]
}
function changeField(key:string,value:string){
  inputs.value[key]=value
  if(key===hoursKey||key==='overtime_rate')inputs.value[payKey]=''
}
const taxFields=[
  ['allowance','本月减除费用'],['deductions','专项附加及其他税前扣除'],['exempt','本月免税收入'],['relief','本月减免税额']
] as const
const openingFields=[
  ['prior_base','上月末累计计税余额'],['prior_paid','累计已预扣税额'],['prior_relief','累计减免税额']
] as const
async function run(action:()=>Promise<void>){
  if(busy.value)return
  busy.value=true
  try{await action()}catch(e){ElMessage.error(e instanceof Error?e.message:'工资条计算失败')}
  finally{busy.value=false}
}
function open(){
  return run(async()=>{
    const data=await api(root+'source'+query())
    source.value=data
    confirmed.value=false
    result.value=null
    inputs.value={}
    for(const [key] of [...wageFields,...taxFields,...openingFields]){
      const value=data.inputs?.[key]??(key==='expected_hours'?data.scheduled_hours:null)
      if(overrideKeys.includes(key)){inputs.value[key]=String(value??'');continue}
      inputs.value[key]=String(value??(key==='allowance'?5000:key==='attendance_bonus'?200:
        ['expected_hours','prior_base','prior_paid'].includes(key)||key==='overtime_rate'&&Number(data.overtime_hours)>0?'':0))
    }
    visible.value=true
  })
}
function calculate(publish=false,draft=false){
  return run(async()=>{
    const overtime=Number(hours.value)
    if(overtime!==0 && (overtime<1||!Number.isInteger(overtime*2)))
      throw new Error('加班时长请填 0 或从 1 小时起按半小时递增，如 1、1.5、2')
    const body:Record<string,unknown>={...inputs.value,confirm_missing:confirmed.value}
    for(const key of overrideKeys)if(body[key]==='')delete body[key]
    if(body.overtime_rate==='' && (body[payKey]!=null||Number(hours.value)===0))body.overtime_rate='0'
    if(source.value.prior)for(const [key] of openingFields)delete body[key]
    if(Object.values(body).some(value=>value===''))throw new Error('请补齐空白项，无金额请填 0')
    const revision=publish?'&revision='+result.value.revision:''
    const data=await api(root+'calculate'+query()+revision+(draft?'&save_draft=true':''),body)
    if(!publish){result.value=data;return}
    visible.value=false
    emit('published')
    ElMessage.success(draft?'薪酬草稿已保存':'工资条已发布，员工可下载')
  })
}
</script>

<template>
  <el-button type="primary" :disabled="disabled" :loading="busy" @click="open">{{summary?(published?'重新核算':'核算薪酬'):published?'重新生成工资条':'生成工资条'}}</el-button>
  <el-dialog v-model="visible" width="min(680px, 94vw)" top="5vh" title="月度工资条" append-to-body destroy-on-close>
    <div v-if="source" class="payroll">
      <strong>{{source.company}} · {{source.employee}} · {{month}}</strong>
      <p v-if="!result">基本薪资 {{source.salary??'未录入'}} 元　个人公积金 {{source.housing}} 元</p>
      <table class="insurance">
        <thead><tr><th>社保明细（元）</th><th>个人社保</th><th>公司社保（仅展示）</th></tr></thead>
        <tbody>
          <tr v-for="item in statement.insurance_breakdown" :key="item.label">
            <td>{{item.label}}</td><td>{{item.employee??'—'}}</td><td>{{item.company??'—'}}</td>
          </tr>
          <tr v-if="!statement.insurance_breakdown?.length"><td colspan="3">本月未录入分险种明细</td></tr>
        </tbody>
        <tfoot><tr><th>社保合计</th><th>{{statement.social}}</th><th>{{statement.social_company??'—'}}</th></tr></tfoot>
      </table>
      <p>考勤 {{source.days}} 天　考勤加班 {{source.overtime_hours}} 小时　缺勤 {{source.absence_hours}} 小时</p>
      <template v-if="!result">
        <div v-if="source.scheduled_hours" class="schedule">
          周日单休，扣除法定节假日，应出勤 {{source.scheduled_hours/8}} 天 × 8 小时 = {{source.scheduled_hours}} 小时
          <el-button v-if="Number(inputs.expected_hours)!==source.scheduled_hours" link type="primary" @click="inputs.expected_hours=String(source.scheduled_hours)">恢复自动值</el-button>
        </div>
        <p v-else>该年份暂无节假日日历，请核对应出勤小时数。</p>
        <el-checkbox v-if="source.missing.length" v-model="confirmed">缺少{{source.missing.join('、')}}记录，确认按零计算</el-checkbox>
        <el-form label-position="top" class="fields" :disabled="busy">
          <el-form-item v-for="[key,label] in wageFields" :key="key" :label="label">
            <el-input :model-value="fieldValue(key)" inputmode="decimal" @update:model-value="changeField(key,$event)">
              <template v-if="overrideKeys.includes(key)" #suffix>
                <el-button v-if="inputs[key]" link type="primary" @click="changeField(key,'')">{{key===hoursKey?'用考勤':'自动计算'}}</el-button>
              </template>
            </el-input>
          </el-form-item>
        </el-form>
        <p>实际出勤 {{source.actual_hours}} 小时，迟到 {{source.late_count}} 次。出勤达到应出勤小时且迟到不超过 3 次计全勤奖。其他扣款在税后扣除。</p>
        <p>加班每天满 1 小时起算，之后每满半小时加计 0.5 小时。加班补贴计入加班工资。修改时长或单价会重新计算补贴，可直接填写最终金额。</p>
        <p>缺勤扣款默认按基本薪资 ÷ 应出勤小时数 × 缺勤小时数计算。可手填金额（含 0），点击“自动计算”恢复。</p>
        <strong>居民工资薪金累计预扣（元）</strong>
        <p>按所选月份发薪。补贴默认计税，个人社保和公积金已扣除，请勿重复填写。</p>
        <template v-if="!source.prior">
          <el-alert type="warning" :closable="false" title="缺少上月累计数据，请补录本年度在本公司的累计值。计税余额为累计收入减去各项扣除，可为负数，无则填 0。"/>
          <el-form label-position="top" class="fields" :disabled="busy">
            <el-form-item v-for="[key,label] in openingFields" :key="key" :label="label">
              <el-input v-model="inputs[key]" inputmode="decimal"/>
            </el-form-item>
          </el-form>
        </template>
        <p v-else>期初累计计税余额 {{source.prior.base}} 元　已预扣 {{source.prior.paid}} 元</p>
        <el-form label-position="top" class="fields" :disabled="busy">
          <el-form-item v-for="[key,label] in taxFields" :key="key" :label="label">
            <el-input v-model="inputs[key]" inputmode="decimal"/>
          </el-form-item>
        </el-form>
      </template>
      <template v-else>
        <p>计薪加班 {{result.overtime_hours}} 小时　全勤状态　{{!result.days?'无考勤':result.full?'全勤':'非全勤'}}</p>
        <div v-for="line in result.lines" :key="line.label" class="line" :class="{total:line.total,info:line.display_only}">
          <span>{{line.label}}</span><span>{{line.amount==='—'?'—':line.amount+' 元'}}</span>
        </div>
        <p>累计计税余额 {{result.cumulative.base}} 元　预扣率 {{result.tax_rate}}%　速算扣除数 {{result.quick}} 元</p>
        <p>{{source.version?'发布将替换该月原工资条。':''}}确认后员工可下载此工资条。</p>
      </template>
    </div>
    <template #footer>
      <el-button :disabled="busy" @click="result?result=null:visible=false">{{result?'返回修改':'取消'}}</el-button>
      <el-button v-if="result && !source.version" :loading="busy" @click="calculate(true,true)">保存草稿</el-button>
      <el-button type="primary" :loading="busy" @click="calculate(!!result)">{{result?'确认发布':'计算并预览'}}</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.payroll {max-height:68vh;overflow:auto;padding:0 8px;font-variant-numeric:tabular-nums}
.insurance {width:100%;border-collapse:collapse;font-size:13px;margin-top:12px}
.insurance :is(th,td) {padding:5px 10px;text-align:right;border-bottom:1px solid var(--el-border-color-lighter)}
.insurance :is(th,td):first-child {text-align:left}
.insurance th {background:#f5f8f7;color:#246651}
.schedule {color:var(--el-color-primary);font-size:13px}
.fields {display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:0 12px;margin-top:12px}
.line {display:flex;justify-content:space-between;padding:7px 12px;border-bottom:1px solid var(--el-border-color-lighter)}
.info {color:var(--el-text-color-secondary)}
.total {background:var(--el-color-primary-light-9);color:var(--el-color-primary);font-weight:600}
</style>
