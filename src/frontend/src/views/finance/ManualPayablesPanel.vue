<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { isAxiosError } from 'axios'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { useAuthStore } from '@/stores/auth'
import { createClientUuid } from '@/utils/clientUuid'
import { confirmManualPayable, createManualPayable, getManualPayable, listManualPayables,
  manualOptions, priceManualPayable } from '@/api/financeManualPayables'
import type { ManualPayable, ManualPayableInput, ManualPayableInputLine, ManualPayableOptions,
  ManualPricingLine } from '@/types/financeManualPayables'
import PayableReconciliation from './PayableReconciliation.vue'
import { ledgerToday, ledgerRequestError } from './supplierLedgerDisplay'

const props = defineProps<{ showList: boolean }>()
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const allowed = (op: 'add' | 'change' | 'confirm') => auth.user?.is_superuser || auth.hasPermission(`finance.${op}_purchasepayable`)
const list = ref<ManualPayable[]>([])
const options = ref<ManualPayableOptions>({suppliers: [], factories: []})
const page = ref(1)
const total = ref(0)
const pageSize = ref(20)
const search = ref('')
const query = ref('')
const refresh = ref(0)
const loading = ref(false)
const listError = ref('')
const error = ref('')
const saving = ref(false)
const loadingOptions = ref(false)
const loadingDetail = ref(false)
const detail = ref<ManualPayable>()
const detailId = ref('')
watch(() => route.query.manual_id, id => { detailId.value = typeof id === 'string' ? id : '' }, {immediate:true})
const creating = ref(false)
const partyType = ref<'suppliers' | 'factories'>('suppliers')
const party = ref('')
const date = ref('')
const number = ref('')
const note = ref('')
const lines = ref<ManualPayableInputLine[]>([])
const priceLines = ref<ManualPricingLine[]>([])
const priceDirty = ref(false)
const etag = ref('')
const readVersion = ref(0)
let key = ''
const retryInput = ref<ManualPayableInput>()
const disabled = computed(() => saving.value || !!retryInput.value)
function newLine(): ManualPayableInputLine {
  return {line_number: 0, task_number: '', item_name: '', specification: '', quantity: '', unit: '', unit_price: null, amount: null}
}
function showError(e: unknown, fallback: string) {
  const details = isAxiosError(e) && e.response?.data?.error?.details
  function values(v: unknown): string[] {
    if (typeof v === 'string') return [v]
    return v && typeof v === 'object' ? Object.values(v).flatMap(values) : []
  }
  return values(details).join('；') || ledgerRequestError(e, fallback)
}
function applySearch() { query.value = search.value.trim(); page.value = 1; refresh.value++ }
watch(() => [page.value, query.value, refresh.value, props.showList] as const, async ([p, q, , visible], _, cleanup) => {
  if (!visible) return
  const request = new AbortController(); cleanup(() => request.abort())
  loading.value = true; listError.value = ''
  try {
    const res = await listManualPayables(p, q, request.signal)
    list.value = res.data; total.value = res.meta.total; pageSize.value = res.meta.page_size
  } catch (e) { if (!request.signal.aborted) listError.value = showError(e, '手录应付加载失败') }
  finally { if (!request.signal.aborted) loading.value = false }
}, {immediate: true})
function applyDocument(response: Awaited<ReturnType<typeof getManualPayable>>) {
  detail.value = response.record; etag.value = response.etag; priceDirty.value = false
  priceLines.value = response.record.lines.map(l => ({id:l.id, unit_price:l.unit_price, amount:l.amount}))
}
watch(() => [detailId.value, readVersion.value] as const, async ([id], _, cleanup) => {
  const req = new AbortController(); cleanup(() => req.abort())
  detail.value = undefined; priceLines.value = []; error.value = ''; loadingDetail.value = false
  if (!id) return
  creating.value = false; loadingDetail.value = true
  try { const res = await getManualPayable(id, req.signal); if (!req.signal.aborted) applyDocument(res) }
  catch (e) { if (!req.signal.aborted) error.value = showError(e, '应付详情加载失败') }
  finally { if (!req.signal.aborted) loadingDetail.value = false }
}, {immediate: true})
function open(id: string) { detailId.value = id }
function close() {
  if (saving.value) return
  creating.value = false; error.value = ''; retryInput.value = undefined
  detailId.value = ''
  if (route.query.manual_id) void router.replace({ query: {...route.query, manual_id:undefined} })
}
async function loadOptions() {
  loadingOptions.value = true; error.value = ''
  try { options.value = await manualOptions() }
  catch(e) { error.value = showError(e, '往来单位加载失败') }
  finally { loadingOptions.value = false }
}
function begin() {
  if (saving.value || !allowed('add')) return
  error.value = ''; detailId.value = ''
  key = createClientUuid()
  partyType.value = 'suppliers'; party.value = ''; date.value = ledgerToday()
  number.value = ''; note.value = ''; lines.value = [newLine()]; options.value = {suppliers:[],factories:[]}
  creating.value = true; retryInput.value = undefined
  void loadOptions()
}
async function submit() {
  if (saving.value) return
  if (!party.value || !date.value || !lines.value.length || lines.value.some(l => !l.item_name.trim() || !l.quantity || !l.unit.trim())) {
    error.value = '请选择往来单位和收货日期，每行填写品名、数量和单位。'; return
  }
  const input = retryInput.value || {
    request_key:key, supplier_id:partyType.value === 'suppliers' ? party.value : null,
    factory_id:partyType.value === 'factories' ? party.value : null, business_date:date.value,
    document_number:number.value.trim(), note:note.value.trim(),
    lines:lines.value.map((l,i) => ({...l,line_number:i+1,unit_price:l.unit_price || null,amount:l.amount || null})),
  }
  saving.value = true; error.value = ''
  try {
    const res = await createManualPayable(input)
    retryInput.value = undefined; creating.value = false; refresh.value++
    open(res.record.id); ElMessage.success('手录应付已保存')
  } catch(e) {
    if (isAxiosError(e) && (!e.response || e.response.status>=500)) retryInput.value = input
    error.value = showError(e, '保存结果待核实，请以原内容重试。')
  } finally { saving.value = false }
}
async function update(action: 'pricing' | 'confirm') {
  if (!detail.value || saving.value) return
  saving.value = true; error.value = ''
  try {
    const id = detail.value.id
    const res = action === 'confirm' ? await confirmManualPayable(id,etag.value)
      : await priceManualPayable(id,priceLines.value.map(l=>({...l,unit_price:l.unit_price || null,amount:l.amount || null})),etag.value)
    applyDocument(res); refresh.value++; ElMessage.success(action === 'confirm' ? '已确认应付' : '已保存核价')
  } catch(e) { error.value = showError(e,'操作失败，请重新读取详情。') }
  finally { saving.value = false }
}
defineExpose({ begin })
const draft = computed(() => detail.value?.status === 'DRAFT')
</script>

<template>
  <div v-if="showList" class="erp-list-data">
    <div class="erp-list-toolbar manual-toolbar">
      <el-input v-model="search" aria-label="查询手录应付" placeholder="往来单位 / 原单号 / 生产任务单号" clearable @keyup.enter="applySearch" />
      <el-button @click="applySearch">查询</el-button>
    </div>
    <el-alert v-if="listError" type="error" :closable="false" :title="listError"><el-button link @click="refresh++">重试</el-button></el-alert>
    <el-table v-loading="loading" :data="list" row-key="id" empty-text="暂无财务手录应付" @row-dblclick="(row: ManualPayable) => open(row.id)">
      <el-table-column label="财务手录单号" min-width="180"><template #default="{ row }"><el-button type="primary" link @click="open(row.id)">{{ row.number }}</el-button></template></el-table-column>
      <el-table-column prop="party_name" label="往来单位" min-width="180" />
      <el-table-column prop="business_date" label="收货日期" width="125" />
      <el-table-column prop="document_number" label="原单号" min-width="130" />
      <el-table-column label="应付金额（元）" align="right" width="145"><template #default="{row}">{{ row.amount ?? '待核价' }}</template></el-table-column>
      <el-table-column label="状态" width="112"><template #default="{row}">{{ row.status === 'CONFIRMED' ? '已确认' : '待确认' }}</template></el-table-column>
    </el-table>
    <el-pagination v-model:current-page="page" :page-size="pageSize" :total="total" layout="total, prev, pager, next" />
  </div>
  <AppWindowDialog :model-value="creating || !!detailId" :title="creating ? '新增手录应付' : '手录应付详情'" width="1100" :close-on-click-modal="false" @update:model-value="v => { if (!v) close() }">
    <div class="manual-form" v-loading="loadingDetail">
      <el-alert v-if="error" type="error" :closable="false" :title="error">
        <el-button v-if="detailId" link :disabled="saving" @click="readVersion++">重新读取</el-button>
        <el-button v-if="creating && !options[partyType].length" link @click="loadOptions">重读档案</el-button>
      </el-alert>
      <template v-if="creating">
        <div class="manual-toolbar">
          <el-radio-group v-model="partyType" aria-label="档案类型" :disabled="disabled" @change="party=''">
            <el-radio-button value="suppliers">材料供应商</el-radio-button><el-radio-button value="factories">加工厂</el-radio-button>
          </el-radio-group>
          <label>往来单位<el-select v-model="party" aria-label="往来单位" filterable :loading="loadingOptions" :disabled="disabled"><el-option v-for="o in options[partyType]" :key="o.id" :value="o.id" :label="o.name + ' · ' + o.number" /></el-select></label>
          <label>收货日期<el-date-picker v-model="date" type="date" value-format="YYYY-MM-DD" :disabled="disabled" /></label>
          <label>原送货单号<el-input v-model="number" :disabled="disabled" /></label>
        </div>
        <div class="lines-scroll"><table class="manual-lines"><thead><tr><th>生产任务单号</th><th>品名</th><th>规格</th><th>数量</th><th>单位</th><th>单价</th><th>原单金额（元）</th><th></th></tr></thead>
          <tbody><tr v-for="(line,i) in lines" :key="i">
            <td><el-input v-model="line.task_number" aria-label="生产任务单号" :disabled="disabled" /></td>
            <td><el-input v-model="line.item_name" aria-label="品名" :disabled="disabled" /></td>
            <td><el-input v-model="line.specification" aria-label="规格" :disabled="disabled" /></td>
            <td><el-input v-model="line.quantity" aria-label="数量" inputmode="decimal" :disabled="disabled" /></td>
            <td><el-input v-model="line.unit" aria-label="单位" :disabled="disabled" /></td>
            <td><el-input v-model="line.unit_price" aria-label="单价" inputmode="decimal" :disabled="disabled" /></td>
            <td><el-input v-model="line.amount" aria-label="原单金额" inputmode="decimal" :disabled="disabled" /></td>
            <td><el-button link :disabled="disabled || lines.length===1" @click="lines.splice(i,1)">移除</el-button></td>
          </tr></tbody></table></div>
        <el-button :disabled="disabled" @click="lines.push(newLine())">添加明细</el-button>
        <label>备注<el-input v-model="note" type="textarea" :disabled="disabled" /></label>
      </template>
      <template v-if="detail">
        <div class="manual-toolbar"><strong>{{ detail.party_name }}</strong><span>{{ detail.number }}</span><span>收货 {{ detail.business_date }}</span><span>原单 {{ detail.document_number || '—' }}</span><span>{{ draft ? '待确认' : '已确认' }}</span></div>
        <div class="manual-toolbar">
          <span>应付 {{ detail.amount ?? '待核价' }}</span>
          <span>账期 {{ detail.payment_term_months == null ? '—' : detail.payment_term_months + ' 个月' }}</span>
          <span>到期月份 {{ detail.due_month?.slice(0, 7) || '—' }}</span>
          <span>经办 {{ detail.recorded_by_name }}</span>
          <span v-if="detail.confirmed_by_name">确认 {{ detail.confirmed_by_name }}</span>
        </div>
        <p v-if="detail.note">{{ detail.note }}</p>
        <el-table :data="detail.lines" row-key="id">
          <el-table-column prop="task_number" label="生产任务单号" min-width="125" />
          <el-table-column prop="item_name" label="品名" min-width="120" /><el-table-column prop="specification" label="规格" min-width="120" />
          <el-table-column prop="quantity" label="数量" /><el-table-column prop="unit" label="单位" />
          <el-table-column label="单价" min-width="105"><template #default="{row,$index}"><el-input v-if="draft && allowed('change') && priceLines[$index]" v-model="priceLines[$index]!.unit_price" :disabled="saving" inputmode="decimal" aria-label="核定单价" @input="priceDirty=true; priceLines[$index]!.amount=null" /><span v-else>{{ row.unit_price ?? '—' }}</span></template></el-table-column>
          <el-table-column label="金额（元）" min-width="120"><template #default="{row,$index}"><el-input v-if="draft && allowed('change') && priceLines[$index]" v-model="priceLines[$index]!.amount" :disabled="saving" inputmode="decimal" aria-label="核定金额" @input="priceDirty=true" /><span v-else>{{ row.amount ?? '—' }}</span></template></el-table-column>
        </el-table>
        <h3>仓库收货核对</h3><PayableReconciliation :id="detail.id" source="manual" @changed="readVersion++; refresh++" />
      </template>
    </div>
    <template #footer>
      <el-button :disabled="saving" @click="close">关闭</el-button>
      <el-button v-if="creating" type="primary" :loading="saving" @click="submit">{{ retryInput ? '按原内容重试' : '保存应付' }}</el-button>
      <el-button v-if="draft && allowed('change')" :disabled="!priceDirty" :loading="saving" @click="update('pricing')">保存核价</el-button>
      <el-button v-if="draft && allowed('confirm')" type="primary" :disabled="priceDirty || detail?.amount == null" :loading="saving" @click="update('confirm')">确认应付</el-button>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.manual-toolbar { display: flex; flex-wrap: wrap; align-items: end; gap: 12px; }
.manual-toolbar > .el-input { width: min(330px, 100%); }
.manual-toolbar label { display: grid; gap: 4px; min-width: 155px; }
.manual-toolbar .el-select { width: 260px; }
.manual-form { display: grid; gap: 14px; padding: 12px; }
.manual-form > .el-button { justify-self: start; }
.manual-form h3 { margin: 4px 0 0; }
.lines-scroll { overflow: auto; }
.manual-lines { width: 100%; min-width: 810px; border-spacing: 5px; }
.manual-lines th { text-align: left; font-weight: 500; }
.manual-lines td:last-child { width: 44px; }
</style>
