<script setup lang="ts">
import { focusTableInputBelow } from '@/utils/tableInputFocus'
import { computed,onMounted,ref,watchPostEffect } from 'vue'
import { useRouter } from 'vue-router'
import { AxiosError, isCancel } from 'axios'
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { ElMessage } from 'element-plus'
import { fetchAssemblyPreview, fetchWarehouseReceiptPreview, submitAssemblyReceipt, submitWarehouseReceipt } from '@/api/finishedReceipts'
import { fetchInventoryOptions } from '@/api/inventory'
import type { AssemblySubmission, AssemblyPreview, FinishedPlacement, WarehouseReceiptBatch } from '@/types/finishedReceipts'
import type { InventoryOptions } from '@/types/inventory'
import FinishedPlacementFields, { selectedFinishedLocation, validBoxQuantity } from './FinishedPlacementFields.vue'
import '@/styles/finishedReceipts.scss'
const props = defineProps<{ scheduleProductId?: string | (string | null)[] | null; warehouseEntry?: boolean; warehouseDirect?: boolean }>()
const emit = defineEmits<{ closed: []; submitted: [] }>()
const visible = ref(true)
const router = useRouter()
const planId = typeof props.scheduleProductId === 'string' ? props.scheduleProductId : ''
const planPattern=/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const sourceError=planPattern.test(planId)?'':'入库来源参数无效，请从装配作业计划的产品行进入成品入库。'
const preview=ref<AssemblyPreview>(),loading=ref(false),saving=ref(false),error=ref('')
const quantities = ref<Record<string, string>>({})
const date = ref('')
type ReceiptRequest = { direct?: false; payload: AssemblySubmission; etag: string }
 | { direct: true; payload: WarehouseReceiptBatch; etag: string }
const pending = ref<ReceiptRequest | null>(null)
const options = ref<InventoryOptions>()
const placements = ref<Record<string, FinishedPlacement>>({})
const storagePrefix = props.warehouseDirect ? 'warehouse-finished-receipt' : 'assembly-receipt'
let storagePlanId = planId
const owned = useIdentityOwnedStorage({
 storage: 'session', key: userId => `${storagePrefix}:${storagePlanId}:user:${userId}`,
 legacyKeys: () => [`assembly-receipt:${storagePlanId}`],
})
const storageBlocked = ref(false)
const rows = computed(() => preview.value ? [preview.value, ...(preview.value.other_products ?? [])] : [])
const enteredRows = computed(() => rows.value.filter(row => quantities.value[row.schedule_product_id]?.trim()))
const multiple = computed(() => rows.value.length > 1)
const receiptTable = ref<HTMLTableElement>()
const opened = ref(false)
let focused = false
watchPostEffect(() => {
 if (focused || !opened.value || loading.value || pending.value || storageBlocked.value) return
 const input = receiptTable.value?.querySelector<HTMLInputElement>('.quantity-cell input:not(:disabled)')
 if (input) {
  focused = true
  input.focus()
 }
})
const canEnter = computed(() => rows.value.some(row => row.remaining_receivable > 0 && !(props.warehouseDirect && row.pending_receipt)))
const hasPendingReceipt = computed(() => props.warehouseDirect && rows.value.some(row => row.pending_receipt))
function displayQuantity(row: AssemblyPreview, value: number | undefined) {
 return value === undefined ? '—' : `${value.toLocaleString('zh-CN')} ${row.unit_name}`
}
function unavailable(row: AssemblyPreview) {
 if (props.warehouseDirect && row.pending_receipt) return '请确认原单'
 if (row.remaining_receivable > 0) return ''
 if (props.warehouseDirect) return '已足量登记'
 if (!row.reporting_basis_ready) return '待完善报工'
 if (row.received_total >= row.order_maximum) return '已足量登记'
 return row.reported_minimum ? '暂无可入' : '待报工'
}
function quantityError(row: AssemblyPreview) {
 const raw = quantities.value[row.schedule_product_id]?.trim()
 if (!raw) return ''
 const value = Number(raw)
 if (!/^\d+$/.test(raw) || !Number.isSafeInteger(value) || value < 1) return '入库数量必须为正整数。'
 return value > row.remaining_receivable ? `最多可入库 ${displayQuantity(row, row.remaining_receivable)}` : ''
}
function closeWhileIdle(done: () => void) { if (!saving.value) done() }
function viewRecords() {
 visible.value = false
 const filters = (multiple.value || props.warehouseEntry) && preview.value?.production_task_id
  ? { production_task_id: preview.value.production_task_id } : { schedule_product_id:planId }
 void router.push(props.warehouseEntry
  ? { name:'finished-goods-inventory', query:{ tab:'pending', ...filters } }
  : { name:'workshop-finished-receipt-records', query: filters })
}
let pendingRaw:string|null=null
function checkStorage():boolean {
 if(!owned.isCurrent()){storageBlocked.value=true;error.value='身份尚未核验或已变化，请核验身份后重新打开弹窗。';return false}
 try{if(owned.legacyExists()){storageBlocked.value=true;error.value='发现历史无主待核对记录，已原样隔离保留并暂停新提交。请联系管理员人工核对，不能认领或删除后重试。';return false}return !storageBlocked.value}
 catch{storageBlocked.value=true;error.value='浏览器无法读取待核对记录，已暂停新提交，请联系管理员人工核对。';return false}
}
function consumePending():boolean {
 try{if(pendingRaw===null||!owned.removeIfUnchanged(pendingRaw))throw Error('pending changed');pending.value=null;pendingRaw=null;storagePlanId=planId;return true}
 catch{storageBlocked.value=true;error.value='待核对记录已变化或无法更新，已保留记录并暂停提交，请联系管理员人工核对。';return false}
}
function restorePending(ids: string[]): boolean {
 if (pending.value) return true
 try {
  for (const id of ids) {
   storagePlanId = id
   if (!checkStorage()) return false
   const raw = owned.read()
   if (raw === null) continue
   const value = JSON.parse(raw) as ReceiptRequest
   const payload = value?.payload
   if (!payload?.request_id || payload.schedule_product_id !== id || !value.etag) throw Error()
   const lines = 'lines' in payload ? payload.lines : [payload]
   if (!Array.isArray(lines) || !lines.length || new Set(lines.map(line => line.schedule_product_id)).size !== lines.length ||
     !lines.every(line => planPattern.test(line.schedule_product_id) && Number.isSafeInteger(line.received_quantity) && line.received_quantity > 0)) throw Error()
   if (!!value.direct !== !!props.warehouseDirect || (value.direct && !value.payload.lines.every(line =>
     line.location_id && (line.quantity_per_box === null || (Number.isSafeInteger(line.quantity_per_box) && line.quantity_per_box > 0))))) throw Error()
   pendingRaw = raw
   pending.value = value
   date.value = payload.receipt_date
   quantities.value = Object.fromEntries(lines.map(line => [line.schedule_product_id, String(line.received_quantity)]))
   return true
  }
  storagePlanId = planId
  return true
 } catch {
  storageBlocked.value = true
  error.value = '原提交记录无法读取，已保留并暂停提交，请联系管理员人工核对，避免重复登记。'
  return false
 }
}
function message(cause:unknown) {
 if (!(cause instanceof AxiosError)) return '页面操作失败，请重试。'
 const detail = cause.response?.data?.error
 const fields = detail?.field_errors as Record<string, string[]> | undefined
 return (props.warehouseDirect && fields && Object.values(fields).flat().find(text => typeof text === 'string'))
  || detail?.message || '请求失败，请重试。'
}
async function load() {
 if(sourceError){error.value=sourceError;return}
 if(!checkStorage())return
 loading.value=true;error.value=''
 try {
  owned.assertCurrent()
  const [data, choices] = props.warehouseDirect
   ? await Promise.all([fetchWarehouseReceiptPreview(planId), fetchInventoryOptions()])
   : [await fetchAssemblyPreview(planId), undefined] as const
  owned.assertCurrent()
  preview.value = data
  if (!restorePending((data.other_products ?? []).map(row => row.schedule_product_id))) return
  if (choices) {
   options.value = choices
   for (const row of rows.value) {
    const id = row.schedule_product_id
    const saved = pending.value?.direct && pending.value.payload.lines.find(line => line.schedule_product_id === id)
    if (saved) {
     const location = choices.locations.find(item => item.id === saved.location_id)
     placements.value[id] = { warehouseId: location?.warehouse_id ?? '', zoneId: location?.zone ?? '',
      locationId: saved.location_id, perBox: String(saved.quantity_per_box ?? '') }
    } else {
     placements.value[id] ??= { warehouseId: '', zoneId: '', locationId: '', perBox: '' }
     if (row.pending_receipt) delete quantities.value[id]
    }
   }
  }
  date.value||=data.receipt_date
 }catch(cause){if(isCancel(cause)||!owned.isCurrent())return;preview.value=undefined;error.value=message(cause)}finally{if(owned.isCurrent())loading.value=false}
}
function submission(): ReceiptRequest | undefined {
 const entered = enteredRows.value
 if (!entered.length) { error.value = multiple.value ? '请至少填写一行入库数量。' : '入库数量必须为正整数。'; return }
 for (const row of entered) {
  const warning = quantityError(row)
  if (!warning) continue
  if (Number(quantities.value[row.schedule_product_id]) > row.remaining_receivable) {
   ElMessage.warning({message: `${row.actual_color || row.product_name} ${warning}`, duration: 3000, grouping: true})
  } else error.value = warning
  return
 }
 if (!date.value) { error.value = '请选择日期。'; return }
 const etag = preview.value!.etag
 if (!etag) { error.value = '入库版本缺失，请刷新后重试。'; return }
 const base = { request_id: crypto.randomUUID(), schedule_product_id: planId, receipt_date: date.value }
 if (props.warehouseDirect) {
  const lines: WarehouseReceiptBatch['lines'] = []
  for (const row of entered) {
   const id = row.schedule_product_id
   const placement = placements.value[id]
   const label = [row.product_name, row.actual_color].filter(Boolean).join(' ')
   if (row.pending_receipt) { error.value = `${label} 已有待确认入库单，请先确认原单。`; return }
   if (!selectedFinishedLocation(options.value, placement)) { error.value = `请为 ${label} 选择成品仓、库区和库位。`; return }
   if (!validBoxQuantity(placement.perBox)) { error.value = `${label} 每箱数量必须为正整数，或留空。`; return }
   lines.push({ schedule_product_id: id, received_quantity: Number(quantities.value[id]),
    location_id: placement.locationId, quantity_per_box: placement.perBox === '' ? null : Number(placement.perBox) })
  }
  return { direct: true, etag, payload: { ...base, lines } }
 }
 if (!multiple.value) return { etag, payload: { ...base, received_quantity: Number(quantities.value[planId]) } }
 const lines = entered.map(({ schedule_product_id }) => ({ schedule_product_id, received_quantity: Number(quantities.value[schedule_product_id]) }))
 return { etag, payload: { ...base, lines } }
}
async function submit() {
 if(!checkStorage()||sourceError||saving.value||loading.value||(!preview.value&&!pending.value))return
 error.value=''
 if(!pending.value){
  const value = submission()
  if (!value) return
  try{if(owned.read()!==null)throw Error('existing pending');const raw=JSON.stringify(value);owned.write(raw);pendingRaw=raw;pending.value=value}catch{storageBlocked.value=true;error.value='浏览器无法保存提交编号或已有待核对记录，请重新打开弹窗核对，暂勿提交。';return}
 }
 saving.value=true
 try{
  owned.assertCurrent()
  if(owned.read()!==pendingRaw){storageBlocked.value=true;error.value='待核对记录已变化，请重新打开弹窗并联系管理员人工核对。';return}
  const result = pending.value.direct
   ? await submitWarehouseReceipt(pending.value.payload, pending.value.etag)
   : await submitAssemblyReceipt(pending.value.payload, pending.value.etag)
  owned.assertCurrent()
  if(!consumePending())return
  quantities.value = {}
  ElMessage.success(`${props.warehouseDirect ? '已确认入库' : '已提交待入库'}：${result.receipt_number}`)
  emit('submitted')
  visible.value = false
 }catch(cause){
  if(isCancel(cause)||!owned.isCurrent())return
  const status=cause instanceof AxiosError?cause.response?.status:undefined
  const code=cause instanceof AxiosError?cause.response?.data?.error?.code:undefined
  if(status&&([400,412,428].includes(status)||(status===409&&['CONFLICT','RECEIPT_REQUEST_DELETED','DATABASE_MIGRATION_REQUIRED'].includes(code??'')))){if(!consumePending())return;error.value=message(cause)}
  else error.value=code==='RECEIPT_REQUEST_CONFLICT'?message(cause):'提交结果尚未确认，请点击“核对本次提交”使用原编号核对，不要另建单据。'
 }finally{if(owned.isCurrent())saving.value=false}
}
// 新前端的操作引导按这些状态说明下一步，只读不改
defineExpose({ preview, rows, quantities, date, pending, loading, saving, error, storageBlocked, unavailable, quantityError })
onMounted(()=>{
 if(sourceError){error.value=sourceError;return}
 if (restorePending([planId])) void load()
})
</script>
<template>
 <AppWindowDialog v-model="visible" title="成品入库" :width="1400" class="fg-window"
  :close-on-click-modal="false" :before-close="closeWhileIdle" destroy-on-close @opened="opened = true" @closed="emit('closed')">
  <section class="assembly-receipt-content" v-loading="loading">
   <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
   <ElAlert v-if="pending" title="本次提交结果尚未确认，填写内容已锁定。请使用下方“核对本次提交”核对原请求，避免重复入库。" type="warning" :closable="false" show-icon />
   <template v-if="preview">
    <ElAlert v-if="hasPendingReceipt" title="已有待确认入库单的款色请点「入库记录」确认原单，其他款色可照常入库。" type="warning" :closable="false" show-icon />
    <ElAlert v-if="!warehouseDirect && !multiple && !preview.reporting_basis_ready" title="装配工序或有效工价明细未完整设置，当前可入库为0，请先完善报工依据。" type="warning" :closable="false" show-icon />
    <ElForm label-position="top" :disabled="storageBlocked||!owned.isCurrent()||saving||!!pending" @submit.prevent="submit">
     <div class="fg-table-card">
      <div class="fg-table-scroll">
       <table ref="receiptTable" class="fg-table compact assembly-receipt-table" @keydown.down.enter="focusTableInputBelow" aria-label="成品入库明细">
        <colgroup><col v-for="(width, index) in [112, 0, 110, 86, 180, 86, 94, 87, 98, 103, 144, 150]"
          :key="index" :style="width ? { width: `calc(${width}px - var(--receipt-trim, 0px))` } : undefined" /></colgroup>
        <thead><tr>
         <th scope="col">生产任务单号</th><th scope="col">产品</th><th scope="col">品号</th><th scope="col">货号</th><th scope="col">规格</th><th scope="col">颜色</th>
         <th scope="col" class="num">订单数量</th><th scope="col" class="num">已入库</th><th scope="col" class="num">待仓库确认</th>
         <th scope="col" class="num">剩余可入库</th><th scope="col">本次入库数量</th><th scope="col">入库日期</th>
        </tr></thead>
        <tbody><tr v-for="(row, index) in rows" :key="row.schedule_product_id">
         <td :title="row.task_number">{{ row.task_number }}</td>
         <td :title="row.product_name">{{ row.product_name }}</td>
         <td :title="row.product_number">{{ row.product_number || '—' }}</td>
         <td :title="row.item_number">{{ row.item_number || '—' }}</td>
         <td :title="row.specification">{{ row.specification || '—' }}</td>
         <td :title="row.actual_color">{{ row.actual_color || '—' }}</td>
         <td class="num">{{ displayQuantity(row, row.order_quantity) }}</td>
         <td class="num">{{ displayQuantity(row, row.confirmed_received_total) }}</td>
         <td class="num">{{ displayQuantity(row, row.confirmed_received_total === undefined ? undefined : row.received_total - row.confirmed_received_total) }}</td>
         <td class="num">{{ displayQuantity(row, row.remaining_receivable) }}</td>
         <td class="quantity-cell">
          <ElTooltip :disabled="!quantityError(row) || !!pending" :content="quantityError(row)" placement="top">
           <ElInput v-model="quantities[row.schedule_product_id]" :class="{ 'quantity-error': !pending && quantityError(row) }"
             :aria-label="multiple ? (row.actual_color || row.product_name) + '本次入库数量' : '本次入库数量'"
             inputmode="numeric" :disabled="(warehouseDirect && row.pending_receipt) || (!row.remaining_receivable && !quantities[row.schedule_product_id])"
             :placeholder="unavailable(row) || '填写数量'"><template v-if="!unavailable(row) || quantities[row.schedule_product_id]" #suffix>{{ row.unit_name }}</template></ElInput>
          </ElTooltip>
         </td>
         <td v-if="index === 0" :rowspan="rows.length"><ElDatePicker v-model="date" aria-label="入库日期" type="date" format="YYYY-MM-DD" value-format="YYYY-MM-DD" :clearable="false" placeholder="选择日期" /></td>
        </tr></tbody>
       </table>
      </div>
     </div>
     <template v-if="warehouseDirect">
      <section v-for="row in enteredRows" :key="row.schedule_product_id" class="fg-section receipt-placement">
       <h2 class="fg-detail-heading">{{ [row.product_name, row.product_number, row.actual_color].filter(Boolean).join(' · ') }}</h2>
       <FinishedPlacementFields inline :placement="placements[row.schedule_product_id]" :options="options" />
      </section>
     </template>
    </ElForm>
   </template>
  </section>
  <template #footer>
   <ElButton v-if="preview" class="assembly-receipt-records" :disabled="saving" @click="viewRecords">入库记录</ElButton>
   <ElButton :disabled="saving" @click="visible=false">关闭</ElButton>
   <ElButton :disabled="storageBlocked||!owned.isCurrent()||!!sourceError||saving||loading" @click="load">刷新</ElButton>
   <ElButton type="primary" data-testid="submit-finished-receipt" :loading="saving" :disabled="storageBlocked||!owned.isCurrent()||!!sourceError||(!canEnter&&!pending)||loading" @click="submit">{{ pending ? '核对本次提交' : warehouseDirect ? '确认入库' : '提交' }}</ElButton>
  </template>
 </AppWindowDialog>
</template>

<style scoped lang="scss">
.assembly-receipt-content { display: grid; grid-template-columns: minmax(0, 1fr); gap: 12px; min-height: 50px; }
.fg-table.assembly-receipt-table.compact { min-width: 1340px; }
.assembly-receipt-table .quantity-error :deep(.el-input__wrapper) { box-shadow: inset 0 0 0 1px var(--el-color-danger); }
.assembly-receipt-table td { height: 48px; }
.assembly-receipt-table tbody td.quantity-cell:last-child { border-right: 1px solid var(--erp-table-grid); }
.assembly-receipt-content .fg-table-scroll { container-type: inline-size; }
@container (max-width: 1339px) {
 .fg-table.assembly-receipt-table.compact {
  --receipt-trim: 12px;
  min-width: 1196px;
  th, td { padding-inline: 10px; }
 }
}
.assembly-receipt-table td :deep(.el-date-editor) { width: 100%; }
.assembly-receipt-records { margin-right: auto; }
.receipt-placement { margin: 12px 0 0; }
.receipt-placement .fg-detail-heading { margin: 0 0 12px; }
</style>
