<script setup lang="ts">
import { compactDecimal } from '@/utils/compactDecimal'
import { createClientUuid } from '@/utils/clientUuid'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { isAxiosError, isCancel } from 'axios'
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage'
import { canOpenPage } from '@/router/pageAccess'
import { ElMessage } from 'element-plus'
import { ArrowLeft, Printer, Refresh } from '@element-plus/icons-vue'
import { useRoute, useRouter } from 'vue-router'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import TubeOutsourcingDetailTable from '@/components/outsourcing/TubeOutsourcingDetailTable.vue'
import TubeOutsourcingPlanDetail from '@/components/outsourcing/TubeOutsourcingPlanDetail.vue'
import OutsourcingPrintDialog from '@/components/outsourcing/OutsourcingPrintDialog.vue'
import { isTubeSprayOrder } from '@/utils/outsourcingPrint'
import SewingGroupPlanDetail from '@/components/outsourcing/SewingGroupPlanDetail.vue'
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue'
import { cancelTubeOrder, fetchTubeOrder, findTubeAction } from '@/api/tubeOutsourcing'
import { fetchPrintOrder } from '@/api/cutPiecePrinting'
import { fetchTubeReceiptPreview } from '@/api/tubeReceipts'
import { useAuthStore } from '@/stores/auth'
import type { TubeOrderDetail, TubePendingAction } from '@/types/tubeOutsourcing'
import type { TubeReceiptPreview } from '@/types/tubeReceipts'
import { formatOutsourcingMoney } from '@/utils/outsourcingPrices'
import { materialSpecificationValue } from '@/utils/componentSourceColumns'
import { isCuttingSource, isDirectSource, sewingMemberLabel, tubeMaterialColumn, tubeOrderStatusLabel, tubeSourceLabels } from '@/utils/tubeOutsourcing'
import '@/styles/tubeOutsourcingDetail.scss'

// 独立外发单及一次性回货已退役：委外总单在本页办理取消，收发在总单组件内分次办理；
// 总单下已发出的批次单只读展示。
const props = defineProps<{ printTracking?: boolean }>()
interface Column { key: string; label: string; width: number; num?: boolean }
const route = useRoute(), router = useRouter(), auth = useAuthStore()
const warehouseWorkspace = computed(() => route.meta?.outsourcingWorkspace === 'warehouse')
const warehouseArgs = computed<[true] | []>(() => warehouseWorkspace.value ? [true] : [])
const listPath = computed(() => warehouseWorkspace.value ? '/warehouse/outsourcing' : '/workshop/outsourcing')
const canOpenList = computed(() => canOpenPage(warehouseWorkspace.value ? 'warehouse-outsourcing' : 'workshop-outsourcing', auth))
const orderId = typeof route.params.id === 'string' ? route.params.id : ''
const requestedAction = computed(() => typeof route.query?.action === 'string' ? route.query.action : undefined)
const detail = ref<TubeOrderDetail | null>(null)
const printPreview = ref(false)
const loading = ref(false), saving = ref(false), readError = ref(''), readStatus = ref<number | undefined>()
const storageError = ref(false), pending = ref<TubePendingAction | null>(null)
const dialog = ref<'' | 'cancel'>('')
const cancellationRemark = ref('')
const owned = useIdentityOwnedStorage({ storage: 'local', key: uid => `tube-outsourcing-action:v1:${uid}:${orderId}`, legacyKeys: [`tube-outsourcing-action:v1:unknown:${orderId}`] })
const identityBlocked = computed(() => !owned.isCurrent())
const storageReason = ref('本地请求记录无法安全读取或清理，已暂停新操作，请先核对原请求结果。')
let pendingRaw: string | null = null
let disposed = false, readSequence = 0
function storageAvailable(): boolean {
  if (!owned.isCurrent()) return false
  try {
    if (!owned.legacyExists()) return true
    storageReason.value = '发现身份不明的历史待核对请求，已原样隔离并暂停提交。请人工核对原业务结果，不能将其归入当前账号。'
  } catch (cause) {
    if (isCancel(cause) || !owned.isCurrent()) return false
    storageReason.value = '浏览器本地存储不可用，已暂停提交。请恢复存储后核对原请求。'
  }
  storageError.value = true
  return false
}

const labels = tubeSourceLabels
const source = computed(() => detail.value?.source_kind)
const cutting = computed(() => isCuttingSource(source.value))
const direct = computed(() => isDirectSource(source.value))
const categoryName = computed(() => cutting.value ? '裁片' : '管材')
const pageTitle = computed(() => props.printTracking || detail.value?.screen_print_pieces ? '裁片丝印外发单'
  : detail.value?.sewing_inputs ? '车缝外发单' : `${categoryName.value}${detail.value?.is_plan ? '委外加工单' : '外发单'}`)
const materialName = computed(() => cutting.value ? '辅料' : '五金')
const quantityUnit = computed(() => cutting.value ? '套' : '支')
const sourceLabel = computed(() => source.value ? labels[source.value] || '—' : '—')
const state = computed(() => detail.value?.status || '')
const stateLabel = computed(() => tubeOrderStatusLabel(state.value, detail.value?.is_plan, detail.value?.screen_print_pieces))
const showDetails = computed(() => !identityBlocked.value && Boolean(detail.value) && !loading.value && !readError.value)
const canPrintSpray = computed(() => !warehouseWorkspace.value && showDetails.value && !props.printTracking && detail.value && isTubeSprayOrder(detail.value))
const rows = computed(() => detail.value?.lines || [])
const materialRows = computed(() => detail.value?.materials || [])
const locked = computed(() => identityBlocked.value || loading.value || saving.value || Boolean(pending.value) || storageError.value || !showDetails.value)
const hasLines = computed(() => rows.value.length > 0 && Number(detail.value?.total_quantity) > 0)
const canCancel = computed(() => !warehouseWorkspace.value && !locked.value && detail.value?.is_plan === true && detail.value.permissions.can_cancel === true
  && (Boolean(detail.value.sewing_group_id) || (state.value === 'PENDING_DISPATCH' && (hasLines.value || Boolean(detail.value.internal_sewing_parts?.length)))))
const hasDispatched = computed(() => ['PROCESSING', 'COMPLETED'].includes(state.value))
const quantityLabel = computed(() => `${hasDispatched.value ? '已发' : state.value === 'CANCELLED' ? '原单' : '待发'}${quantityUnit.value}数`)
const footerLabel = computed(() => hasDispatched.value ? '已发出' : state.value === 'CANCELLED' ? '原单数量' : '待发出')
const locationLabel = computed(() => direct.value ? `${cutting.value ? '车缝' : '金工'}车间 · 已报工未入库` : [detail.value?.warehouse_name, detail.value?.zone_name].filter(Boolean).join(' / ') || '—')
const statusNote = computed(() => state.value === 'PROCESSING' ? '本批已发出 · 回货在委外总单中分次登记' : state.value === 'COMPLETED' ? '本批回货已登记结束' : state.value === 'CANCELLED' ? '原单保留 · 未办理实际发出' : state.value === 'PENDING_DISPATCH' ? '尚未发出' : '')
const info = computed(() => [
  ['生产任务单', detail.value?.task_number], ['外发单号', detail.value?.order_number], ['订单号', detail.value?.task_order_number], ['排产单号', detail.value?.schedule_number],
  ['订单量', detail.value ? `${format(detail.value.quantity)} ${detail.value.unit || ''}` : '—'], ['计划发出日', detail.value?.planned_dispatch_date], ['预计回货日', detail.value?.expected_return_date],
  ['产品名称', detail.value?.product_name], ['品号', detail.value?.product_number], ['货号', detail.value?.item_number],
  [cutting.value ? '外发工艺' : '订单喷塑色', cutting.value ? detail.value?.craft_name : detail.value?.color], ['建单日期', dateText(detail.value?.created_at)], ['建单人', detail.value?.created_by_name],
])
const commonColumns: Column[] = [
  { key: 'part_name', label: '部位', width: 100 }, { key: 'material', label: '材质', width: 75 },
  { key: 'shape', label: '形状', width: 80 },
  { key: 'specification', label: '规格', width: 140 }, { key: 'thickness', label: '厚度 mm', width: 85 },
  { key: 'cutting_length_mm', label: '切割长度 mm', width: 110 }, { key: 'raw_color', label: '原料颜色', width: 100 },
  { key: 'spray_color', label: '喷塑颜色', width: 90 }, { key: 'factory_name', label: '加工厂', width: 130 },
]
const columns = computed<Column[]>(() => [
  ...(cutting.value ? [
    { key: 'part_name', label: '部位', width: 100 }, { key: 'fabric_material', label: '材质', width: 90 },
    { key: 'specification', label: '规格', width: 140 }, { key: 'fabric_color', label: '颜色', width: 90 },
    { key: 'pieces_per_set', label: '每套片数', width: 90, num: true }, { key: 'completed_craft_name', label: '加工状态', width: 100 },
    { key: 'factory_name', label: '加工厂', width: 130 },
  ] : commonColumns),
  ...(source.value === 'RAW_PIPE' ? [{ key: 'pieces_per_bar', label: '切割支数 支/根', width: 115, num: true }, { key: 'raw_bar_length_m', label: '原材料长度 m/根', width: 130, num: true }] : []),
  { key: 'quantity', label: `${quantityLabel.value}（${quantityUnit.value}）`, width: 130, num: true },
  ...(source.value === 'RAW_PIPE' ? [
    { key: 'stock_quantity', label: hasDispatched.value ? '已扣（根）' : state.value === 'CANCELLED' ? '原单折算（根）' : '待扣（根）', width: 105, num: true },
    { key: 'meters', label: hasDispatched.value ? '已扣（米）' : state.value === 'CANCELLED' ? '原单折算（米）' : '待扣（米）', width: 115, num: true },
  ] : []),
  ...(!warehouseWorkspace.value ? [
    ...(!cutting.value ? [
      { key: 'unit_area_sqm', label: '单支面积（㎡）', width: 120, num: true },
      { key: 'line_area_sqm', label: '本行面积（㎡）', width: 120, num: true },
      { key: 'price_unit', label: '计价方式', width: 95 },
    ] : []),
    { key: 'unit_price', label: cutting.value ? `加工单价（元/${quantityUnit.value}）` : '加工单价', width: 145, num: true },
    { key: 'planned_amount', label: '计划金额（元）', width: 135, num: true },
  ] : []),
])
const materialColumns: Column[] = [
  { key: 'name', label: '材料名称', width: 150 }, { key: 'specification', label: '规格', width: 120 },
  { key: 'material', label: '材质', width: 90 }, { key: 'color', label: '颜色', width: 90 },
  { key: 'factory_name', label: '加工厂', width: 140 },
  { key: 'quantity', label: '外发数量', width: 120, num: true }, { key: 'unit', label: '单位', width: 70 },
  { key: 'warehouse_name', label: '来源仓库', width: 130 }, { key: 'zone_name', label: '来源库区', width: 120 },
]
function format(value: unknown): string {
  if (value === null || value === undefined || value === '' || !Number.isFinite(Number(value))) return '—'
  return Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 2 })
}
function meters(value: unknown): string { return value !== null && value !== undefined && value !== '' && Number.isFinite(Number(value)) ? compactDecimal(Number(value).toFixed(2)) : '—' }
function materialQuantity(value: unknown): string {
  return value === null || value === undefined || value === '' || !Number.isFinite(Number(value)) ? '—' : Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 4 })
}
function dateText(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}
function errorText(cause: unknown, fallback: string): string {
  if (isAxiosError(cause)) {
    const body = cause.response?.data as { error?: { message?: string }; detail?: string } | undefined
    return body?.error?.message || (typeof body?.detail === 'string' ? body.detail : fallback)
  }
  return cause instanceof Error ? cause.message : fallback
}
function warn(message: string) { if (!owned.isCurrent()) return; ElMessage.closeAll(); ElMessage.warning({ message, duration: 4500 }) }
async function loadDetail() {
  if (!owned.isCurrent() || saving.value || pending.value || storageError.value) return
  const sequence = ++readSequence
  loading.value = true; readError.value = ''; readStatus.value = undefined
  detail.value = null
  try {
    let result: TubeOrderDetail
    let preview: TubeReceiptPreview | null = null
    try {
      // 总单预览带仓库回货所需的库区；无回货权限(403)或批次单(404)沿普通详情的权限检查读取。
      owned.assertCurrent()
      if (!props.printTracking) preview = await fetchTubeReceiptPreview(orderId, ...warehouseArgs.value)
      owned.assertCurrent()
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent() || sequence !== readSequence) return
      if (!isAxiosError(cause) || ![403, 404].includes(cause.response?.status ?? 0)) throw cause
    }
    if (!owned.isCurrent() || disposed || sequence !== readSequence) return
    if (preview && (!preview.order || preview.order.id !== orderId || !preview.order.etag || !Array.isArray(preview.order.lines))) throw new Error('外发单详情不完整，请重新加载。')
    if (props.printTracking) result = await fetchPrintOrder(orderId)
    else if (preview?.order.is_plan) result = preview.order
    else {
      owned.assertCurrent()
      result = await fetchTubeOrder(orderId, ...warehouseArgs.value)
      owned.assertCurrent()
    }
    if (!owned.isCurrent() || disposed || sequence !== readSequence) return
    if (result.id !== orderId || !result.etag || !Array.isArray(result.lines)) throw new Error('外发单详情不完整，请重新加载。')
    detail.value = result
  } catch (cause) {
    if (isCancel(cause) || !owned.isCurrent() || disposed || sequence !== readSequence) return
    readStatus.value = isAxiosError(cause) ? cause.response?.status : undefined
    readError.value = errorText(cause, '外发单读取失败，请重新加载。')
  } finally { if (owned.isCurrent() && !disposed && sequence === readSequence) loading.value = false }
}
function openCancel() { if (canCancel.value) { cancellationRemark.value = ''; dialog.value = 'cancel' } }
function closeDialog(value: boolean) { if (!value && !saving.value) dialog.value = '' }
function beforeClose(done: () => void) { if (!saving.value) done() }
function clearPending(): boolean {
  if (!owned.isCurrent()) return false
  try {
    if (pendingRaw === null || !owned.removeIfUnchanged(pendingRaw)) {
      storageError.value = true; storageReason.value = '本地待核对记录已被其他页面更新，未清理新记录。请刷新后人工核对原请求。'
      warn(storageReason.value); return false
    }
    pending.value = null; pendingRaw = null; return true
  } catch (cause) {
    if (isCancel(cause) || !owned.isCurrent()) return false
    storageError.value = true; warn('业务结果已确认，但本地请求记录未能清理。请恢复浏览器存储后刷新页面。'); return false
  }
}
function applyResult(result: TubeOrderDetail) {
  owned.assertCurrent()
  const action = pending.value
  if (!action || result.id !== action.order_id || result.action?.client_request_id !== action.payload.client_request_id || result.action.kind !== action.kind
    || result.status !== 'CANCELLED' || !result.etag || !Array.isArray(result.lines)) throw new Error('操作结果不完整，请继续核对原请求。')
  if (!clearPending()) return
  detail.value = result; readError.value = ''; readStatus.value = undefined; dialog.value = ''
  ElMessage.success({ message: '委外总单已取消，原单保留，库存未发生变化。', duration: 5000 })
}
async function recoverPending(allowRetry = false) {
  const action = pending.value
  if (!action || !owned.isCurrent() || saving.value || storageError.value) return
  saving.value = true
  try {
    owned.assertCurrent()
    const result = await findTubeAction(action.order_id, action.payload.client_request_id, ...warehouseArgs.value)
    owned.assertCurrent()
    if (!disposed) applyResult(result)
  } catch (cause) {
    if (isCancel(cause) || !owned.isCurrent() || disposed) return
    if (isAxiosError(cause) && cause.response?.status === 404) {
      let replaySubmitted = false
      try {
        // 原请求未登记时仍只能重放原编号、原内容、原版本；先读取真实状态及权限。
        owned.assertCurrent()
        const current = await fetchTubeOrder(action.order_id, ...warehouseArgs.value)
        owned.assertCurrent()
        if (current.id !== action.order_id || !current.etag || !Array.isArray(current.lines)) throw new Error('原单详情不完整，请继续核对原请求。')
        if (['PROCESSING', 'COMPLETED', 'CANCELLED'].includes(current.status)) {
          // 第一次404和读取终态之间，原POST可能刚提交；再次查原编号后才能归因。
          try { owned.assertCurrent(); const confirmed = await findTubeAction(action.order_id, action.payload.client_request_id, ...warehouseArgs.value); owned.assertCurrent(); if (!disposed) applyResult(confirmed) }
          catch (confirmationCause) {
            if (isCancel(confirmationCause) || !owned.isCurrent()) return
            if (!isAxiosError(confirmationCause) || confirmationCause.response?.status !== 404) throw confirmationCause
            if (owned.isCurrent() && !disposed) {
              detail.value = current; readError.value = ''; readStatus.value = undefined; dialog.value = ''
              if (!clearPending()) return
              warn('原请求未登记，单据已由其他操作处理。已按当前真实状态展示，未重复办理。')
            }
          }
          return
        }
        if (!allowRetry) { warn('原请求尚未登记。请点击“核对本次提交”，使用原请求编号继续核对。'); return }
        if (current.id !== action.order_id || current.status !== 'PENDING_DISPATCH' || current.etag !== action.etag || warehouseWorkspace.value || !current.permissions.can_cancel) {
          if (owned.isCurrent() && !disposed) warn('原请求尚未登记，但原单状态、版本或操作权限已变化，不能自动重试。请继续核对原请求。')
          return
        }
        if (!storageAvailable()) return
        owned.assertCurrent()
        replaySubmitted = true
        const result = await cancelTubeOrder(action.order_id, action.payload, action.etag)
        if (owned.isCurrent() && !disposed) applyResult(result)
      } catch (retryCause) {
        if (isCancel(retryCause) || !owned.isCurrent() || disposed) return
        const status = isAxiosError(retryCause) ? retryCause.response?.status : undefined
        const message = errorText(retryCause, '原请求结果仍未确认，请继续核对，不要重新取消。')
        if (replaySubmitted && (status === 403 || status === 404)) {
          // 权限/入口拒绝重放，不证明先前在途请求未提交；再次查原编号，失败仍保留记录。
          try { owned.assertCurrent(); const confirmed = await findTubeAction(action.order_id, action.payload.client_request_id, ...warehouseArgs.value); owned.assertCurrent(); if (!disposed) applyResult(confirmed) }
          catch (confirmationCause) { if (isCancel(confirmationCause) || !owned.isCurrent()) return; if (!disposed) warn(`${message} 原请求结果仍需核对，已保留请求记录，未生成新操作。`) }
          return
        }
        if (replaySubmitted && status && [400, 409, 412, 428].includes(status) && clearPending()) {
          saving.value = false; dialog.value = ''
          await loadDetail()
          if (!owned.isCurrent()) return
        }
        warn(message)
      }
    } else warn(errorText(cause, '提交结果尚未确认，请继续核对原请求，不要重复取消。'))
  } finally { if (owned.isCurrent() && !disposed) saving.value = false }
}
async function submitCancel() {
  if (!owned.isCurrent() || !storageAvailable() || !canCancel.value) return
  const current = detail.value
  if (!current) return
  let action: TubePendingAction
  try {
    // 写入之前固定请求编号和版本，刷新、超时后仅查询这个编号，不重复写。
    if (owned.read() !== null) { warn('另一个页面有待核对的操作，请刷新本页核对后再办理。'); return }
    action = { order_id: orderId, kind: 'CANCEL', etag: current.etag, payload: { client_request_id: createClientUuid(), remark: cancellationRemark.value.trim() } }
    const raw = JSON.stringify(action); owned.write(raw); pendingRaw = raw
  } catch (cause) { if (isCancel(cause) || !owned.isCurrent()) return; storageError.value = true; warn('浏览器无法保存请求编号，本次尚未提交。请允许本站本地存储后重试。'); return }
  pending.value = action; saving.value = true
  try {
    owned.assertCurrent()
    const result = await cancelTubeOrder(orderId, action.payload, action.etag)
    if (owned.isCurrent() && !disposed) applyResult(result)
  } catch (cause) {
    if (isCancel(cause) || !owned.isCurrent() || disposed) return
    const status = isAxiosError(cause) ? cause.response?.status : undefined
    if (status && [400, 403, 404, 409, 412, 428].includes(status)) {
      const message = errorText(cause, '操作未能办理，请刷新后核对原单。')
      if (clearPending()) {
        dialog.value = ''; saving.value = false
        await loadDetail()
        if (!owned.isCurrent()) return
      }
      warn(message)
    } else {
      // 连接中断、服务器错误或登录失效不能等同于未写入，先查原请求。
      try { owned.assertCurrent(); const result = await findTubeAction(action.order_id, action.payload.client_request_id, ...warehouseArgs.value); owned.assertCurrent(); if (!disposed) applyResult(result) }
      catch (confirmationCause) { if (isCancel(confirmationCause) || !owned.isCurrent()) return; if (!disposed) { dialog.value = ''; warn('提交结果尚未确认，请点击“核对本次提交”，继续核对原请求，避免重复办理。') } }
    }
  } finally { if (owned.isCurrent() && !disposed) saving.value = false }
}
onMounted(async () => {
  if (!orderId) { readError.value = '外发单编号缺失，请返回列表重新打开。'; return }
  if (props.printTracking) { await loadDetail(); return }
  if (!storageAvailable()) return
  try {
    const raw = owned.read(); pendingRaw = raw
    if (raw !== null) {
      // 只有总单取消会登记待核对请求；独立外发单的发出请求已随接口退役，旧记录按损坏处理并原样保留。
      const value = JSON.parse(raw) as TubePendingAction
      if (!value || value.order_id !== orderId || value.kind !== 'CANCEL' || typeof value.etag !== 'string' || !value.etag
        || !value.payload || typeof value.payload.client_request_id !== 'string' || !value.payload.client_request_id
        || typeof value.payload.remark !== 'string') throw new Error('记录不完整')
      pending.value = value
    }
  } catch (cause) { if (isCancel(cause) || !owned.isCurrent()) return; storageError.value = true; readError.value = '本地待核对记录无法读取，已暂停办理。请先核对之前的操作结果。'; return }
  if (pending.value) {
    // 详情可读，动作结果仍只按已保存的原请求编号核对。
    try { owned.assertCurrent(); const result = await fetchTubeOrder(orderId, ...warehouseArgs.value); owned.assertCurrent(); detail.value = result }
    catch (cause) { if (isCancel(cause) || !owned.isCurrent()) return; readError.value = errorText(cause, '外发单读取失败。') }
    if (!owned.isCurrent()) return
    await recoverPending()
  } else await loadDetail()
})
onBeforeUnmount(() => { disposed = true; readSequence += 1 })
</script>

<template>
  <section class="tube-outsourcing-detail-page d4-page">
    <header class="page-heading">
      <div class="title-row"><h1>{{ pageTitle }}</h1><span v-if="state && !detail?.sewing_group_id" class="status" :class="state === 'COMPLETED' ? 'success' : state === 'PROCESSING' ? 'info' : state === 'CANCELLED' ? 'neutral' : 'warning'">{{ stateLabel }}</span><span v-if="source && !detail?.sewing_group_id" class="status">{{ sourceLabel }}</span></div>
      <div class="title-row">
        <ElButton v-if="canPrintSpray" :icon="Printer" aria-label="打印喷塑计划" @click="printPreview = true">打印喷塑计划</ElButton>
        <ElButton :icon="ArrowLeft" :disabled="saving" @click="owned.isCurrent() && router.push(canOpenList ? listPath : { name: 'workshop-scheduling' })">{{ canOpenList ? '返回列表' : '返回排产' }}</ElButton>
      </div>
    </header>
    <OutsourcingPrintDialog v-if="printPreview && canPrintSpray && detail"
      :record="{ id: detail.id, record_type: 'TUBE' }" kind="spray" :warehouse="warehouseWorkspace" preview-only @close="printPreview = false" />
    <ElAlert v-if="pending" type="warning" :closable="false" show-icon title="取消结果尚未确认，请核对原请求结果，避免重复取消。" />
    <ElAlert v-if="identityBlocked" type="warning" :closable="false" show-icon title="身份尚未核验或已变化，已暂停本页操作。请核验身份后重新打开本页。" />
    <ElAlert v-if="storageError" type="warning" :closable="false" show-icon :title="storageReason" />
    <SewingGroupPlanDetail v-if="showDetails && detail?.is_plan && detail.sewing_group_id" :order="detail" :warehouse="warehouseWorkspace" :read-only="printTracking" :blocked="locked" :entry-action="requestedAction" @updated="detail = $event" @refresh="loadDetail" @cancel="openCancel" />
    <TubeOutsourcingPlanDetail v-else-if="showDetails && detail?.is_plan" :order="detail" :warehouse="warehouseWorkspace" :read-only="printTracking" :blocked="locked" :entry-action="requestedAction" @updated="detail = $event" @refresh="loadDetail" @cancel="openCancel" />
    <ElButton v-if="pending" type="primary" :loading="saving" :disabled="storageError" @click="recoverPending(true)">核对本次提交</ElButton>
    <template v-if="showDetails && !detail?.is_plan">
      <div class="panel d4-context"><div class="info-grid"><div v-for="[label, value] in info" :key="label" class="info-cell"><span>{{ label }}</span><strong :title="String(value || '—')">{{ value || '—' }}</strong></div></div></div>
      <div class="panel workspace d4-workspace" :class="{ 'd4-workspace--with-materials': materialRows.length > 0 }">
        <div class="section-heading d4-section-heading"><div><h2>外发明细</h2><span class="muted">{{ locationLabel }}</span></div><div class="d4-section-actions"><span class="d4-state-note muted">{{ statusNote }}</span><ElButton :icon="Refresh" :disabled="locked" @click="loadDetail">刷新</ElButton></div></div>
        <div v-if="state !== 'PENDING_DISPATCH'" class="d4-lifecycle">
          <template v-if="hasDispatched"><span class="muted">实际发出日期</span><strong>{{ detail?.actual_dispatch_date || '—' }}</strong><span class="muted">发出经办人</span><strong>{{ detail?.dispatched_by_name || '—' }}</strong></template>
          <template v-else-if="state === 'CANCELLED'"><span class="muted">取消日期</span><strong>{{ dateText(detail?.cancelled_at) }}</strong><span class="muted">取消人</span><strong>{{ detail?.cancelled_by_name || '—' }}</strong><span class="muted">取消备注</span><strong class="d4-cancellation-note" :title="detail?.cancel_remark || '—'">{{ detail?.cancel_remark || '—' }}</strong></template>
        </div>
        <TubeOutsourcingDetailTable :columns="columns" :rows="rows" class="d4-lines" :empty="`此外发单没有${categoryName}明细`">
          <template #cell-part_name="{ row }"><ProcessingMaterialDetails :materials="row"><strong>{{ row.part_name || '—' }}</strong></ProcessingMaterialDetails></template>
          <template #cell-shape="{ row }">{{ tubeMaterialColumn(row, 'shape') }}</template>
          <template #cell-thickness="{ row }">{{ tubeMaterialColumn(row, 'thickness') }}</template>
          <template #cell-spray_color="{ row }">{{ tubeMaterialColumn(row, 'spray_color') }}</template>
          <template #cell-quantity="{ row }"><strong class="brand">{{ format(row.quantity) }}</strong></template>
          <template #cell-pieces_per_bar="{ row }">{{ format(row.pieces_per_bar) }}</template>
          <template #cell-raw_bar_length_m="{ row }">{{ meters(row.raw_bar_length_m) }}</template>
          <template #cell-stock_quantity="{ row }">{{ format(row.stock_quantity) }}</template>
          <template #cell-meters="{ row }">{{ meters(row.meters) }}</template>
          <template #cell-unit_area_sqm="{ row }">{{ formatOutsourcingMoney(row.unit_area_sqm, '—') }}</template>
          <template #cell-line_area_sqm="{ row }">{{ formatOutsourcingMoney(row.line_area_sqm, '—') }}</template>
          <template #cell-price_unit="{ row }">{{ row.price_unit === 'SQUARE_METER' ? '按㎡' : '按支' }}</template>
          <template #cell-unit_price="{ row }">{{ formatOutsourcingMoney(row.unit_price) }}<template v-if="!cutting"> 元/{{ row.price_unit === 'SQUARE_METER' ? '㎡' : '支' }}</template></template>
          <template #cell-planned_amount="{ row }">{{ formatOutsourcingMoney(row.planned_amount) }}</template>
        </TubeOutsourcingDetailTable>
        <section v-if="materialRows.length" class="d4-material-panel" :aria-label="`附带${materialName}`">
          <div class="section-heading"><h2>附带{{ materialName }} · {{ materialRows.length }} 项</h2><span class="muted">按所选加工厂随本单一起发出，不单独回货</span></div>
          <TubeOutsourcingDetailTable :columns="materialColumns" :rows="materialRows" class="d4-material-lines">
            <template #cell-name="{ row }"><ProcessingMaterialDetails :materials="{ input_material_selection_snapshot: row.material_selection_snapshot }">{{ row.name }}</ProcessingMaterialDetails></template><template #cell-specification="{ row }">{{ materialSpecificationValue(row) }}</template><template #cell-quantity="{ row }">{{ materialQuantity(row.quantity) }}</template>
            <template #cell-unit="{ row }">{{ row.unit || '单位未识别' }}</template>
          </TubeOutsourcingDetailTable>
        </section>
        <div class="d4-order-remark"><span class="muted">原单备注</span><p>{{ detail?.remark || '—' }}</p></div>
      </div>
    </template>
    <div v-else-if="!showDetails" class="panel d4-fallback"><ElSkeleton v-if="loading" :rows="9" animated /><template v-else><ElEmpty :description="readError || '此外发单暂无可查看的详情'" /><ElButton v-if="![401, 403, 404].includes(readStatus || 0) && !pending && !storageError" :icon="Refresh" @click="loadDetail">重新加载</ElButton></template></div>
    <footer v-if="showDetails && !printTracking && !detail?.is_plan" class="footer-bar d4-footer">
      <div>{{ footerLabel }} <strong>{{ format(detail?.total_quantity) }}</strong> {{ quantityUnit }} <span class="muted"> · {{ rows.length }} 个部位<span v-if="source === 'RAW_PIPE'"> · {{ format(detail?.total_stock_quantity) }} 根 / {{ meters(detail?.total_meters) }} 米</span></span><span v-if="!warehouseWorkspace && !cutting"> · 喷塑总面积 <strong>{{ formatOutsourcingMoney(detail?.total_area_sqm, '—') }}</strong> ㎡</span><span v-if="!warehouseWorkspace" class="d4-planned-amount"> · 计划加工金额 <strong>{{ formatOutsourcingMoney(detail?.planned_amount) }}</strong> 元</span><small>只读查看 · 发出与回货在委外总单中办理</small></div>
    </footer>
  </section>

  <AppWindowDialog :model-value="dialog === 'cancel'" title="取消委外总单" :width="720" class="tube-outsourcing-detail-dialog" :before-close="beforeClose" :close-on-click-modal="!saving" :close-on-press-escape="!saving" @update:model-value="closeDialog">
    <div class="d4-cancel">
      <div class="info-grid"><div class="info-cell"><span>外发单号</span><strong :title="detail?.order_number">{{ detail?.order_number || '—' }}</strong></div><div v-if="detail?.sewing_group_id" class="info-cell"><span>本次取消的产品</span><strong v-for="product in detail.sewing_products" :key="product.id">{{ sewingMemberLabel(product) }}</strong></div><template v-else><div class="info-cell"><span>当前状态</span><strong>{{ stateLabel }}</strong></div><div class="info-cell"><span>材料来源</span><strong>{{ sourceLabel }}</strong></div><div class="info-cell"><span>原单数量</span><strong v-if="detail?.internal_sewing_parts?.length">本厂 {{ detail.internal_sewing_parts.length }} 个部位，外厂 {{ rows.length }} 个部位</strong><strong v-else>{{ format(detail?.total_quantity) }} {{ quantityUnit }} · {{ rows.length }} 个部位</strong></div></template></div>
      <p class="d4-cancel-text">确认后取消未发生收发的委外总单，原记录保留；仓库库存不发生变化。</p>
      <label class="form-field"><span>取消备注 <small class="muted">选填</small></span><ElInput v-model="cancellationRemark" :disabled="saving || Boolean(pending)" type="textarea" :rows="3" maxlength="2000" placeholder="填写取消原因或调整说明" aria-label="取消备注" /></label>
      <p class="d4-cancel-note muted">需要调整加工厂时，取消后重新创建委外总单。</p>
    </div>
    <template #footer><ElButton :disabled="saving" @click="dialog = ''">保留原单</ElButton><ElButton type="primary" :loading="saving" :disabled="!canCancel" @click="submitCancel">确认取消</ElButton></template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.d4-material-panel { display: flex; flex-direction: column; gap: 12px; min-width: 0; flex-shrink: 0; }
.d4-workspace.d4-workspace--with-materials { overflow: auto; }
.d4-workspace.d4-workspace--with-materials > .d4-lines { flex: none; }
.d4-material-panel > .section-heading { flex-wrap: wrap; }
</style>
