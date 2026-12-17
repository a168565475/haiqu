<script setup lang="ts">
import { focusTableInputBelow } from '@/utils/tableInputFocus'
import { receiptQualitySuffix } from '@/utils/unifiedOutsourcingDisplay'
import { formatOutsourcingMoney } from '@/utils/outsourcingPrices'
import { defaultOutsourcingReceiptWarehouse, isCuttingSource, tubeMaterialColumn, tubeSourceLabels } from '@/utils/tubeOutsourcing'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { isAxiosError, isCancel } from 'axios'
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage'
import { ElMessage } from 'element-plus'
import { ArrowLeft, Refresh } from '@element-plus/icons-vue'
import { useRoute, useRouter } from 'vue-router'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import TubeOutsourcingDetailTable from '@/components/outsourcing/TubeOutsourcingDetailTable.vue'
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue'
import { confirmTubeReceipt, fetchTubeReceipt, fetchTubeReceiptPreview, findTubeReceipt } from '@/api/tubeReceipts'
import { useAuthStore } from '@/stores/auth'
import type { CuttingAttributes, TubeDetailLine } from '@/types/tubeOutsourcing'
import type { TubeReceipt, TubeReceiptPending, TubeReceiptPreview } from '@/types/tubeReceipts'
import '@/styles/tubeCoatingReceipt.scss'

const props = defineProps<{ orderId?: string; embedded?: boolean }>()
const emit = defineEmits<{ closed: []; updated: [receipt: TubeReceipt] }>()
interface Entry extends CuttingAttributes {
  id: string; order_line_id: string; part_name: string; material: string; specification: string; thickness: string
  cutting_length_mm: string; raw_color: string; spray_color: string; factory_id: string; factory_name: string
  dispatched_quantity: string; received: string; reason: string; zone: string; zone_name: string
}
interface Column { key: string; label: string; width: number; num?: boolean }
const auth = useAuthStore(), router = useRouter(), route = useRoute()
const warehouseWorkspace = computed(() => route.meta?.outsourcingWorkspace === 'warehouse')
const warehouseArgs = computed<[true] | []>(() => warehouseWorkspace.value ? [true] : [])
const orderId = props.orderId || (typeof route.params.id === 'string' ? route.params.id : '')
const preview = ref<TubeReceiptPreview | null>(null), rows = ref<Entry[]>([])
const loading = ref(false), saving = ref(false), recordLoading = ref(false), readError = ref(''), readStatus = ref<number | undefined>()
const pending = ref<TubeReceiptPending | null>(null), storageError = ref(false)
const dialog = ref<'' | 'confirm' | 'warehouse'>('')
const receiptDate = ref(''), remark = ref(''), warehouse = ref(''), pendingWarehouse = ref('')
const owned = useIdentityOwnedStorage({ storage: 'local', key: uid => `tube-coating-receipt:v1:${uid}:${orderId}`, legacyKeys: [`tube-coating-receipt:v1:unknown:${orderId}`] })
const identityBlocked = computed(() => !owned.isCurrent())
const storageReason = ref('本地请求记录无法安全读取或清理，已暂停新操作，请先核对原请求结果。')
let pendingRaw: string | null = null
let disposed = false, previewSequence = 0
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
const order = computed(() => preview.value?.order || null)
const cutting = computed(() => order.value ? isCuttingSource(order.value.source_kind) : route.query.category === 'cutting')
const quantityUnit = computed(() => cutting.value ? '套' : '支')
const receiptTitle = computed(() => cutting.value ? '裁片回货入库' : '喷塑入库')
const receivedStage = computed(() => cutting.value ? `已${order.value?.craft_name || '加工'}` : '已喷塑')
const receipt = computed(() => preview.value?.receipt || null)
const sourceLabel = computed(() => order.value ? labels[order.value.source_kind] || '—' : '—')
const isEnded = computed(() => order.value?.status === 'COMPLETED' && Boolean(receipt.value))
const inapplicable = computed(() => Boolean(order.value) && !['PROCESSING', 'COMPLETED'].includes(order.value!.status))
const showDetails = computed(() => !identityBlocked.value && Boolean(preview.value) && !loading.value && !readError.value && !inapplicable.value)
const hasPermission = computed(() => Boolean(auth.user?.is_superuser || auth.hasPermission('outsourcing.confirm_return_outsourcingorder')))
const formLocked = computed(() => loading.value || saving.value || Boolean(pending.value) || storageError.value || !showDetails.value)
const canEdit = computed(() => warehouseWorkspace.value && hasPermission.value && !formLocked.value && !isEnded.value && order.value?.status === 'PROCESSING' && preview.value?.can_receive === true && rows.value.length > 0)
const warehouses = computed(() => preview.value?.warehouses || [])
const zones = computed(() => (preview.value?.zones || []).filter(zone => zone.warehouse_id === warehouse.value))
const defaultZone = computed(() => zones.value.length === 1 ? zones.value[0]!.id : '')
const warehouseLabel = computed(() => receipt.value?.warehouse_name || warehouses.value.find(item => item.id === warehouse.value)?.name || '—')
const actorName = computed(() => receipt.value?.actor_name || preview.value?.actor_name || '—')
const hasInvalidQuantity = computed(() => rows.value.some(row => receivedValue(row) === null))
const totalSent = computed(() => rows.value.reduce((sum, row) => sum + Number(row.dispatched_quantity || 0), 0))
const totalReceived = computed(() => rows.value.reduce((sum, row) => sum + (receivedValue(row) || 0), 0))
const totalDifference = computed(() => totalSent.value - totalReceived.value)
const positiveRows = computed(() => rows.value.filter(row => (receivedValue(row) || 0) > 0))
const info = computed<Array<[string, unknown]>>(() => [
  ['生产任务单', order.value?.task_number], ['外发单号', order.value?.order_number], ['订单号', order.value?.task_order_number], ['排产单号', order.value?.schedule_number],
  ['订单量', order.value ? `${format(order.value.quantity)} ${order.value.unit || ''}` : '—'], ['实际发出日', order.value?.actual_dispatch_date], ['预计回货日', order.value?.expected_return_date],
  ['产品名称', order.value?.product_name], ['品号', order.value?.product_number], ['货号', order.value?.item_number],
  ['材料来源', sourceLabel.value], ['加工厂', `${new Set(rows.value.map(row => row.factory_id)).size} 家`], ['入库状态', receivedStage.value],
])
const warehouseColumnWidths: Record<string, number> = { part_name: 85, material: 60, shape: 60, specification: 100, thickness: 60, cutting_length_mm: 85, raw_color: 65, spray_color: 65, factory_name: 110, dispatched_quantity: 75, received: 100, difference: 75, reason: 170, zone: 120 }
const columns = computed<Column[]>(() => [
  ...(cutting.value ? [
    { key: 'part_name', label: '部位', width: 100 }, { key: 'fabric_material', label: '材质', width: 90 },
    { key: 'specification', label: '规格', width: 140 }, { key: 'fabric_color', label: '颜色', width: 90 },
    { key: 'pieces_per_set', label: '每套片数', width: 90, num: true },
    { key: 'factory_name', label: '加工厂', width: 120 },
  ] : [{ key: 'part_name', label: '部位', width: 95 }, { key: 'material', label: '材质', width: 65 }, { key: 'shape', label: '形状', width: 80 }, { key: 'specification', label: '规格', width: 125 },
  { key: 'thickness', label: '厚度 mm', width: 75 }, { key: 'cutting_length_mm', label: '切割长度 mm', width: 98 },
  { key: 'raw_color', label: '原料颜色', width: 85 }, { key: 'spray_color', label: '喷塑颜色', width: 80 }, { key: 'factory_name', label: '加工厂', width: 120 }]),
  { key: 'dispatched_quantity', label: `实发（${quantityUnit.value}）`, width: 90, num: true }, { key: 'received', label: `实收（${quantityUnit.value}）`, width: 125, num: true },
  { key: 'difference', label: `差额（${quantityUnit.value}）`, width: 85, num: true }, { key: 'reason', label: '差额原因', width: 230 }, { key: 'zone', label: '入库库区', width: 150 },
  ...(!warehouseWorkspace.value ? [{ key: 'unit_price', label: `加工单价（元/${quantityUnit.value}）`, width: 145, num: true }, { key: 'planned_amount', label: '计划金额（元）', width: 135, num: true }] : []),
].map(column => ({ ...column, width: warehouseWorkspace.value ? warehouseColumnWidths[column.key] ?? column.width : column.width })))
const orderLinesById = computed(() => new Map((order.value?.lines || []).map(line => [line.id, line])))
function format(value: unknown): string { return value === null || value === undefined || value === '' || !Number.isFinite(Number(value)) ? '—' : Number(value).toLocaleString('zh-CN') }
function receivedValue(row: Entry): number | null {
  const text = row.received.trim()
  if (!text) return 0
  if (!/^\d+$/.test(text)) return null
  const value = Number(text)
  return Number.isSafeInteger(value) && value >= 0 && value <= 99999999999999 ? value : null
}
function difference(row: Entry): number | null { const value = receivedValue(row); return value === null ? null : Math.max(Number(row.dispatched_quantity) - value, 0) }
function zoneLabel(row: Entry): string { return (receivedValue(row) || 0) > 0 ? isEnded.value ? row.zone_name || '—' : zones.value.find(item => item.id === row.zone)?.name || '—' : '—' }
function warn(message: string) { if (!owned.isCurrent()) return; ElMessage.closeAll(); ElMessage.warning({ message, duration: 4500 }) }
function errorText(cause: unknown, fallback: string): string {
  if (isAxiosError(cause)) {
    const body = cause.response?.data as { error?: { message?: string }; detail?: string } | undefined
    return body?.error?.message || (typeof body?.detail === 'string' ? body.detail : fallback)
  }
  return cause instanceof Error ? cause.message : fallback
}
function rowFromOrder(line: TubeDetailLine): Entry {
  return { ...line, id: line.id, order_line_id: line.id, part_name: line.part_name, material: line.material, specification: line.specification, thickness: line.thickness,
    cutting_length_mm: line.cutting_length_mm, raw_color: line.raw_color, spray_color: line.spray_color, factory_id: line.factory_id, factory_name: line.factory_name,
    dispatched_quantity: line.quantity, received: '', reason: '', zone: defaultZone.value, zone_name: '' }
}
function useReceipt(result: TubeReceipt) {
  if (!preview.value || result.order_id !== orderId || result.source_kind !== preview.value.order.source_kind || result.status !== 'COMPLETED' || !result.id || !result.receipt_number || !result.etag || !Array.isArray(result.lines)) throw new Error('回货结果不完整，请继续核对原请求。')
  preview.value = { ...preview.value, order: { ...preview.value.order, status: 'COMPLETED', etag: result.etag }, etag: result.etag, can_receive: false, receipt: result }
  rows.value = result.lines.map(line => ({ ...line, id: line.id, order_line_id: line.order_line_id, part_name: line.part_name, material: line.material, specification: line.specification, thickness: line.thickness,
    cutting_length_mm: line.cutting_length_mm, raw_color: line.raw_color, spray_color: line.spray_color, factory_id: line.factory_id, factory_name: line.factory_name,
    dispatched_quantity: line.dispatched_quantity, received: line.received_quantity, reason: line.shortage_reason, zone: line.zone_id || '', zone_name: line.zone_name }))
  receiptDate.value = result.receipt_date; warehouse.value = result.warehouse_id || ''; remark.value = result.remark
}
function usePreview(result: TubeReceiptPreview, preserve = true) {
  if (result.order?.id !== orderId || !result.etag || !Array.isArray(result.order.lines) || !Array.isArray(result.warehouses) || !Array.isArray(result.zones)) throw new Error('外发单及收货依据不完整，请重新加载。')
  if (result.order.lines.some(line => !line.id || !/^\d+$/.test(line.quantity) || !Number.isSafeInteger(Number(line.quantity)) || Number(line.quantity) <= 0)) throw new Error('原单实发数量不完整，请重新加载，不能据此办理回货。')
  if (result.order.status === 'COMPLETED' && !result.receipt) throw new Error('单据已结束但最终回货凭证缺失，请核对原请求或重新加载。')
  const previous = new Map(rows.value.map(row => [row.order_line_id, row]))
  preview.value = result
  if (result.receipt) { useReceipt(result.receipt); return }
  if (!preserve || !warehouse.value) warehouse.value = defaultOutsourcingReceiptWarehouse(result.order.source_kind, result.warehouses) ?? ''
  rows.value = result.order.lines.map(line => {
    const row = rowFromOrder(line), old = preserve ? previous.get(line.id) : undefined
    return old ? { ...row, received: old.received, reason: old.reason, zone: row.zone || old.zone } : row
  })
  if (!preserve || !receiptDate.value) receiptDate.value = result.today
  if (!preserve) remark.value = ''
}
async function loadPreview(preserve = true) {
  if (!owned.isCurrent() || !orderId || saving.value || pending.value || storageError.value) return
  const sequence = ++previewSequence
  loading.value = true; readError.value = ''; readStatus.value = undefined
  try {
    owned.assertCurrent()
    const result = await fetchTubeReceiptPreview(orderId, ...warehouseArgs.value)
    owned.assertCurrent()
    if (owned.isCurrent() && !disposed && sequence === previewSequence) usePreview(result, preserve)
  } catch (cause) {
    if (isCancel(cause) || !owned.isCurrent()) return
    if (!disposed && sequence === previewSequence) { readStatus.value = isAxiosError(cause) ? cause.response?.status : undefined; readError.value = errorText(cause, '外发单读取失败，请重新加载。') }
  } finally { if (owned.isCurrent() && !disposed && sequence === previewSequence) loading.value = false }
}
function validateQuantity(row: Entry): boolean {
  if (receivedValue(row) === null) { warn(`${row.part_name}：实收须为有效非负整数，空白按0${quantityUnit.value}处理。`); return false }
  return true
}
function changeWarehouse(id: string) {
  warehouse.value = id
  rows.value.forEach(row => { row.zone = defaultZone.value })
}
function requestWarehouseChange(raw: unknown) {
  if (!canEdit.value || typeof raw !== 'string' || raw === warehouse.value) return
  if (!warehouses.value.some(item => item.id === raw)) return
  if (warehouse.value && positiveRows.value.some(row => row.zone)) { pendingWarehouse.value = raw; dialog.value = 'warehouse'; return }
  changeWarehouse(raw)
}
function confirmWarehouseChange() {
  if (!canEdit.value || !warehouses.value.some(item => item.id === pendingWarehouse.value)) return
  changeWarehouse(pendingWarehouse.value)
  pendingWarehouse.value = ''; dialog.value = ''
}
function validateReceipt(): boolean {
  if (!canEdit.value) { warn(preview.value?.blockers.join('；') || `当前外发单不能办理整单${receiptTitle.value}。`); return false }
  for (const row of rows.value) {
    if (!validateQuantity(row)) return false
    if ((difference(row) || 0) > 0 && !row.reason.trim()) { warn(`${row.part_name}：少回${format(difference(row))}${quantityUnit.value}，请填写差额原因。`); return false }
  }
  if (!receiptDate.value) { warn('请选择收货日期。'); return false }
  if (positiveRows.value.length && !warehouses.value.some(item => item.id === warehouse.value)) { warn('请选择有实收明细的入库仓库。'); return false }
  for (const row of positiveRows.value) { if (!zones.value.some(zone => zone.id === row.zone)) { warn(`${row.part_name}：请选择当前仓库下的入库库区。`); return false } }
  return true
}
function openConfirm() { if (validateReceipt()) dialog.value = 'confirm' }
function closeDialog(value: boolean) { if (!value && !saving.value) { dialog.value = ''; pendingWarehouse.value = '' } }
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
    storageError.value = true; warn('回货结果已确认，但本地请求记录未能清理。请恢复浏览器存储后刷新页面。'); return false
  }
}
function confirmResult(result: TubeReceipt) {
  owned.assertCurrent()
  const request = pending.value
  if (!request || result.client_request_id !== request.payload.client_request_id || result.order_id !== request.order_id
    || !Array.isArray(result.lines) || result.lines.length !== request.payload.lines.length
    || !request.payload.lines.every(line => result.lines.some(item => item.order_line_id === line.order_line_id && item.received_quantity === line.received_quantity))) throw new Error('原请求回货结果不完整，请继续核对。')
  useReceipt(result)
  if (!clearPending()) return
  dialog.value = ''; readError.value = ''; readStatus.value = undefined
  emit('updated', result)
  ElMessage.success({ message: Number(result.total_received_quantity) > 0 ? `已登记 ${result.receipt_number}，整单已入库并结束。` : `已登记 ${result.receipt_number}，整单0回货已结束，未增加库存。`, duration: 5000 })
}
async function completeRequest(result: TubeReceipt) {
  owned.assertCurrent()
  // 刷新时原单读取可能失败；原请求已确认也必须补齐真实订单依据再展示结果。
  if (!preview.value) {
    owned.assertCurrent()
    const current = await fetchTubeReceiptPreview(orderId, ...warehouseArgs.value)
    owned.assertCurrent()
    if (!owned.isCurrent() || disposed) return
    usePreview(current, true)
  }
  confirmResult(result)
}
async function handleRejection(cause: unknown) {
  if (isCancel(cause) || !owned.isCurrent()) return
  const message = errorText(cause, '回货未能办理，请刷新原单后重新核对。')
  if (clearPending()) { saving.value = false; dialog.value = ''; await loadPreview(true) }
  warn(message)
}
async function recoverPending(allowRetry = false) {
  const request = pending.value
  if (!request || !owned.isCurrent() || saving.value || storageError.value) return
  saving.value = true
  try { owned.assertCurrent(); const result = await findTubeReceipt(orderId, request.payload.client_request_id, ...warehouseArgs.value); owned.assertCurrent(); if (owned.isCurrent() && !disposed) await completeRequest(result) }
  catch (cause) {
    if (isCancel(cause) || !owned.isCurrent() || disposed) return
    if (!isAxiosError(cause) || cause.response?.status !== 404) { warn(errorText(cause, '原请求结果仍需核对，请勿重复办理。')); return }
    let replaySubmitted = false
    try {
      owned.assertCurrent()
      const current = await fetchTubeReceiptPreview(orderId, ...warehouseArgs.value)
      owned.assertCurrent()
      if (current.order?.id !== orderId || !current.etag) throw new Error('原单依据不完整，请继续核对原请求。')
      if (current.receipt && current.order.status === 'COMPLETED') {
        // 原POST可能在首次404后刚提交，先二次核对原编号，避免误认为其他操作。
        try { owned.assertCurrent(); const confirmed = await findTubeReceipt(orderId, request.payload.client_request_id, ...warehouseArgs.value); owned.assertCurrent(); if (owned.isCurrent() && !disposed) { usePreview(current, true); confirmResult(confirmed) } }
        catch (confirmationCause) {
          if (isCancel(confirmationCause) || !owned.isCurrent()) return
          if (!isAxiosError(confirmationCause) || confirmationCause.response?.status !== 404) throw confirmationCause
          if (owned.isCurrent() && !disposed) { usePreview(current, true); if (!clearPending()) return; dialog.value = ''; readError.value = ''; warn('原请求未登记，此单已由其他操作完成回货。已展示当前真实结果，未重复办理。') }
        }
        return
      }
      if (!allowRetry) { warn('原请求尚未登记。请点击“核对本次提交”，继续使用原请求编号核对。'); return }
      if (!warehouseWorkspace.value || !hasPermission.value || current.order.status !== 'PROCESSING' || !current.can_receive || current.etag !== request.etag) { warn('原单状态、版本或操作权限已变化，不能自动重试。请继续核对原请求。'); return }
      if (!storageAvailable()) return
      owned.assertCurrent()
      replaySubmitted = true
      const result = await confirmTubeReceipt(orderId, request.payload, request.etag)
      if (owned.isCurrent() && !disposed) { usePreview(current, true); confirmResult(result) }
    } catch (retryCause) {
      if (isCancel(retryCause) || !owned.isCurrent() || disposed) return
      const status = isAxiosError(retryCause) ? retryCause.response?.status : undefined
      if (replaySubmitted && (status === 403 || status === 404)) {
        try { owned.assertCurrent(); const confirmed = await findTubeReceipt(orderId, request.payload.client_request_id, ...warehouseArgs.value); owned.assertCurrent(); if (owned.isCurrent() && !disposed) confirmResult(confirmed) }
        catch (confirmationCause) { if (isCancel(confirmationCause) || !owned.isCurrent()) return; if (!disposed) warn('原请求结果仍需核对，已保留原请求记录，未生成新操作。') }
      } else if (replaySubmitted && status && [400, 409, 412, 428].includes(status)) await handleRejection(retryCause)
      else warn(errorText(retryCause, '原请求结果仍需核对，请勿重复办理。'))
    }
  } finally { if (owned.isCurrent() && !disposed) saving.value = false }
}
async function finishReceipt() {
  if (!owned.isCurrent() || !storageAvailable()) return
  if (!validateReceipt() || saving.value) return
  const current = preview.value
  if (!current) return
  let request: TubeReceiptPending
  try {
    if (owned.read() !== null) { warn('另一个页面有待核对的回货请求，请刷新本页先核对原请求。'); return }
    request = { order_id: orderId, etag: current.etag, payload: { client_request_id: crypto.randomUUID(), receipt_date: receiptDate.value,
      warehouse_id: positiveRows.value.length ? warehouse.value : null, remark: remark.value.trim(),
      lines: rows.value.map(row => ({ order_line_id: row.order_line_id, received_quantity: String(receivedValue(row)), shortage_reason: (difference(row) || 0) > 0 ? row.reason.trim() : '', zone_id: (receivedValue(row) || 0) > 0 ? row.zone : null })) } }
    const raw = JSON.stringify(request); owned.write(raw); pendingRaw = raw
  } catch (cause) { if (isCancel(cause) || !owned.isCurrent()) return; storageError.value = true; warn('浏览器无法保存请求编号，本次尚未提交。请允许本站本地存储后重试。'); return }
  pending.value = request; saving.value = true
  try { owned.assertCurrent(); const result = await confirmTubeReceipt(orderId, request.payload, request.etag); owned.assertCurrent(); if (owned.isCurrent() && !disposed) confirmResult(result) }
  catch (cause) {
    if (isCancel(cause) || !owned.isCurrent() || disposed) return
    const status = isAxiosError(cause) ? cause.response?.status : undefined
    if (status && [400, 403, 404, 409, 412, 428].includes(status)) await handleRejection(cause)
    else {
      try { owned.assertCurrent(); const result = await findTubeReceipt(orderId, request.payload.client_request_id, ...warehouseArgs.value); owned.assertCurrent(); if (owned.isCurrent() && !disposed) confirmResult(result) }
      catch (confirmationCause) { if (isCancel(confirmationCause) || !owned.isCurrent()) return; if (!disposed) { dialog.value = ''; warn('提交结果尚未确认，请点击“核对本次提交”，使用原请求编号核对，避免重复入库或结束。') } }
    }
  } finally { if (owned.isCurrent() && !disposed) saving.value = false }
}
async function showReceipt() {
  if (!owned.isCurrent() || !isEnded.value || pending.value || recordLoading.value || saving.value) return
  recordLoading.value = true
  try { owned.assertCurrent(); const result = await fetchTubeReceipt(orderId, ...warehouseArgs.value); owned.assertCurrent(); if (owned.isCurrent() && !disposed) { useReceipt(result); document.getElementById('d3-receipt-result')?.scrollIntoView({ block: 'nearest' }) } }
  catch (cause) { if (isCancel(cause) || !owned.isCurrent()) return; if (!disposed) warn(errorText(cause, '本次回货记录读取失败，请重试。')) }
  finally { if (owned.isCurrent() && !disposed) recordLoading.value = false }
}
function returnToSource() {
  if (!owned.isCurrent() || saving.value || pending.value) return
  if (props.embedded) { emit('closed'); return }
  void router.push(orderId ? { name: 'warehouse-outsourcing-tube-detail', params: { id: orderId } } : { name: 'warehouse-outsourcing' })
}
function restoreRequest(request: TubeReceiptPending) {
  const saved = request.payload
  receiptDate.value = saved.receipt_date; warehouse.value = saved.warehouse_id || ''; remark.value = saved.remark
  for (const row of rows.value) { const line = saved.lines.find(item => item.order_line_id === row.order_line_id); if (line) { row.received = line.received_quantity; row.reason = line.shortage_reason; row.zone = line.zone_id || '' } }
}
onMounted(async () => {
  if (!orderId || !storageAvailable()) return
  try {
    const raw = owned.read(); pendingRaw = raw
    if (raw !== null) {
      const value = JSON.parse(raw) as TubeReceiptPending, payload = value?.payload
      if (value?.order_id !== orderId || typeof value?.etag !== 'string' || !value.etag || !payload || typeof payload.client_request_id !== 'string' || !payload.client_request_id
        || typeof payload.receipt_date !== 'string' || !payload.receipt_date || typeof payload.remark !== 'string'
        || (payload.warehouse_id !== null && typeof payload.warehouse_id !== 'string') || !Array.isArray(payload.lines) || !payload.lines.length
        || !payload.lines.every(line => line && typeof line.order_line_id === 'string' && typeof line.received_quantity === 'string' && /^\d+$/.test(line.received_quantity)
          && typeof line.shortage_reason === 'string' && (line.zone_id === null || typeof line.zone_id === 'string'))) throw new Error('记录不完整')
      pending.value = value
    }
  } catch (cause) { if (isCancel(cause) || !owned.isCurrent()) return; storageError.value = true; readError.value = '本地待核对请求无法读取，已暂停办理。请先核对之前的回货结果。'; return }
  if (pending.value) {
    loading.value = true
    try { owned.assertCurrent(); const result = await fetchTubeReceiptPreview(orderId, ...warehouseArgs.value); owned.assertCurrent(); if (owned.isCurrent() && !disposed) { usePreview(result, false); if (!result.receipt) restoreRequest(pending.value!) } }
    catch (cause) { if (isCancel(cause) || !owned.isCurrent()) return; if (!disposed) readError.value = errorText(cause, '外发单读取失败，请核对原请求。') }
    finally { if (owned.isCurrent() && !disposed) loading.value = false }
    if (owned.isCurrent() && !disposed) await recoverPending(false)
  } else await loadPreview(false)
})
defineExpose({ canClose: () => !saving.value })
onBeforeUnmount(() => { disposed = true; previewSequence += 1 })
</script>

<template>
  <section class="tube-coating-receipt-page d3-page" :class="{ 'is-embedded': embedded, 'warehouse-compact': warehouseWorkspace }">
    <header v-if="!embedded" class="page-heading">
      <div class="title-row"><h1>{{ receiptTitle }}</h1><span class="status">外发入库</span><span v-if="order" class="status" :class="isEnded ? 'success' : inapplicable ? 'neutral' : 'info'">{{ isEnded ? '已结束' : order.status === 'PENDING_DISPATCH' ? '待外发' : order.status === 'CANCELLED' ? '已取消' : '加工中' }}</span></div>
      <div class="actions"><ElButton :icon="ArrowLeft" :disabled="saving || Boolean(pending)" @click="returnToSource">{{ orderId ? '返回外发单' : '返回委外管理' }}</ElButton></div>
    </header>
    <ElAlert v-if="pending && !showDetails" title="提交结果尚未确认，请核对本次原请求结果，避免重复入库或结束。当前填写内容已锁定。" type="warning" :closable="false" show-icon />
    <ElAlert v-if="identityBlocked" title="身份尚未核验或已变化，已暂停本页操作。请核验身份后重新打开本页。" type="warning" :closable="false" show-icon />
    <ElAlert v-if="storageError" :title="storageReason" type="warning" :closable="false" show-icon />
    <template v-if="showDetails">
      <div class="panel d3-context"><div class="info-grid"><div v-for="[label, value] in info" :key="label" class="info-cell"><span>{{ label }}</span><strong :title="String(value || '—')">{{ value || '—' }}</strong></div></div></div>
      <ElAlert v-if="pending" title="提交结果尚未确认，请核对本次原请求结果，避免重复入库或结束。当前填写内容已锁定。" type="warning" :closable="false" show-icon />
      <div id="d3-receipt-result" class="panel workspace d3-workspace">
        <div class="section-heading d3-section-heading"><div><h2>{{ isEnded ? '整单回货结果' : '整单实际回货' }}</h2><span class="muted">{{ isEnded ? `${receivedStage} · 本单已登记结束${receiptQualitySuffix(receipt?.quality_status)}` : '按实物逐部位填写 · 空白或0按未回货登记' }}</span></div><ElButton v-if="!isEnded" :icon="Refresh" :disabled="formLocked" @click="loadPreview(true)">刷新原单</ElButton></div>
        <div v-if="preview?.blockers.length && !isEnded" class="notice warning">{{ preview.blockers.join('；') }}</div>
        <div class="field-grid d3-receipt-fields">
          <label class="form-field required"><span>收货日期</span><ElDatePicker v-model="receiptDate" type="date" value-format="YYYY-MM-DD" format="YYYY-MM-DD" popper-class="schedule-date-popper tube-coating-date-popper" placeholder="选择日期" aria-label="收货日期" :disabled="!canEdit" /></label>
          <label class="form-field" :class="{ required: positiveRows.length > 0 }"><span>入库仓库 <small v-if="!positiveRows.length" class="muted">无实收可不选</small></span><ElSelect :model-value="warehouse" :disabled="!canEdit" placeholder="选择目标仓库" aria-label="入库仓库" popper-class="tube-coating-select-popper" @update:model-value="requestWarehouseChange"><ElOption v-for="item in warehouses" :key="item.id" :value="item.id" :label="item.name" /><ElOption v-if="receipt?.warehouse_id && !warehouses.some(item => item.id === receipt?.warehouse_id)" :value="receipt.warehouse_id" :label="receipt.warehouse_name" /></ElSelect></label>
          <label class="form-field"><span>入库经办人</span><ElInput :model-value="actorName" readonly aria-label="入库经办人" /></label>
          <label class="form-field"><span>入库状态</span><ElInput :model-value="receivedStage" readonly aria-label="入库状态" /></label>
        </div>
        <TubeOutsourcingDetailTable :columns="columns" :rows="rows" class="erp-table-editor d3-lines" @keydown.down.enter="focusTableInputBelow" :empty="`此外发单没有可办理的实发${cutting ? '裁片' : '管材'}明细`">
          <template #cell-part_name="{ row }"><ProcessingMaterialDetails :materials="orderLinesById.get(row.order_line_id) || {}"><strong>{{ row.part_name }}</strong></ProcessingMaterialDetails></template>
          <template #cell-shape="{ row }">{{ tubeMaterialColumn(orderLinesById.get(row.order_line_id) || {}, 'shape') }}</template>
          <template #cell-dispatched_quantity="{ row }">{{ format(row.dispatched_quantity) }}</template>
          <template #cell-unit_price="{ row }">{{ formatOutsourcingMoney(orderLinesById.get(row.order_line_id)?.unit_price) }}</template>
          <template #cell-planned_amount="{ row }">{{ formatOutsourcingMoney(orderLinesById.get(row.order_line_id)?.planned_amount) }}</template>
          <template #cell-received="{ row }"><strong v-if="!canEdit" class="brand">{{ receivedValue(row) === null ? '—' : format(receivedValue(row)) }}</strong><ElInput v-else v-model="row.received" inputmode="numeric" :aria-label="`${row.part_name}实收${quantityUnit}数`" placeholder="0或空白" @blur="validateQuantity(row)"><template #suffix>{{ quantityUnit }}</template></ElInput></template>
          <template #cell-difference="{ row }"><strong :class="{ brand: (difference(row) || 0) > 0 }">{{ difference(row) === null ? '—' : format(difference(row)) }}</strong></template>
          <template #cell-reason="{ row }"><span v-if="!canEdit" class="cell-text" :title="(difference(row) || 0) > 0 ? row.reason : '—'">{{ (difference(row) || 0) > 0 ? row.reason : '—' }}</span><ElInput v-else v-model="row.reason" class="reason" :disabled="difference(row) === 0" :aria-label="`${row.part_name}差额原因`" :placeholder="difference(row) === 0 ? '全回，无需填写' : '少回须填写原因'" maxlength="2000" /></template>
          <template #cell-zone="{ row }"><span v-if="!canEdit">{{ zoneLabel(row) }}</span><ElSelect v-else v-model="row.zone" :disabled="!(receivedValue(row) || 0) || !warehouse" :placeholder="(receivedValue(row) || 0) > 0 ? '选择库区' : '不入库'" :aria-label="`${row.part_name}入库库区`" popper-class="tube-coating-select-popper"><ElOption v-for="zone in zones" :key="zone.id" :value="zone.id" :label="zone.name" /></ElSelect></template>
        </TubeOutsourcingDetailTable>
        <label class="form-field d3-remark"><span>入库备注 <small class="muted">选填</small></span><ElInput v-model="remark" type="textarea" :rows="2" :readonly="!canEdit" maxlength="2000" placeholder="填写本次收货或存放说明" aria-label="入库备注" /></label>
      </div>
    </template>
    <div v-else class="panel d3-fallback">
      <ElSkeleton v-if="loading" :rows="9" animated />
      <template v-else><ElEmpty :description="!orderId ? '请从仓库委外管理选择外发单办理入库' : readError || (order?.status === 'CANCELLED' ? `此外发单已取消，不能办理${receiptTitle}` : order?.status === 'PENDING_DISPATCH' ? `此外发单尚未实际发出，不能办理${receiptTitle}` : '暂无可办理的回货明细')" /><ElButton v-if="orderId && readError && ![401, 403, 404].includes(readStatus || 0) && !pending && !storageError" :icon="Refresh" @click="loadPreview(true)">重新加载</ElButton></template>
    </div>
    <footer class="footer-bar d3-footer">
      <div class="d3-footer-total"><span>实发 <strong>{{ showDetails ? format(totalSent) : '—' }}</strong> {{ quantityUnit }}</span><span>实收 <strong>{{ showDetails && !hasInvalidQuantity ? format(totalReceived) : '—' }}</strong> {{ quantityUnit }}</span><span>差额 <strong>{{ showDetails && !hasInvalidQuantity ? format(totalDifference) : '—' }}</strong> {{ quantityUnit }}</span><span v-if="showDetails && !warehouseWorkspace">计划加工金额 <strong>{{ formatOutsourcingMoney(order?.planned_amount) }}</strong> 元</span><small v-if="isEnded" :title="receipt?.receipt_number">已结束 · {{ positiveRows.length ? `${positiveRows.length}个部位已入${receivedStage}公共库存` : `整单实收0${quantityUnit}，未增加库存` }}</small></div>
      <ElButton v-if="pending" type="primary" :loading="saving" :disabled="storageError" @click="recoverPending(true)">核对本次提交</ElButton>
      <ElButton v-else-if="isEnded" :loading="recordLoading" @click="showReceipt">查看入库记录</ElButton>
      <ElButton v-else type="primary" :disabled="!canEdit" @click="openConfirm">{{ !hasInvalidQuantity && totalReceived === 0 ? '确认整单结束' : '确认整单入库' }}</ElButton>
    </footer>
  </section>

  <AppWindowDialog :model-value="dialog === 'confirm'" :title="totalReceived ? `确认${receiptTitle}并结束外发单` : '确认整单0回货并结束外发单'" :fullscreen="warehouseWorkspace" :width="warehouseWorkspace ? 1800 : 1640" class="tube-coating-receipt-dialog" :before-close="beforeClose" :close-on-click-modal="!saving" :close-on-press-escape="!saving" @update:model-value="closeDialog">
    <div class="d3-confirm">
      <div class="info-grid d3-confirm-context"><div class="info-cell"><span>生产任务单</span><strong>{{ order?.task_number || '—' }}</strong></div><div class="info-cell"><span>外发单号</span><strong>{{ order?.order_number || '—' }}</strong></div><div class="info-cell"><span>产品名称</span><strong>{{ order?.product_name || '—' }}</strong></div><div class="info-cell"><span>材料来源</span><strong>{{ sourceLabel }}</strong></div><div class="info-cell"><span>收货日期</span><strong>{{ receiptDate }}</strong></div><div class="info-cell"><span>经办人</span><strong>{{ actorName }}</strong></div><div class="info-cell"><span>目标仓库</span><strong>{{ totalReceived ? warehouseLabel : '无实收，不增加库存' }}</strong></div><div class="info-cell"><span>入库状态</span><strong>{{ receivedStage }}</strong></div></div>
      <TubeOutsourcingDetailTable :columns="columns" :rows="rows" class="d3-confirm-lines" :class="{ 'warehouse-compact': warehouseWorkspace }">
        <template #cell-part_name="{ row }"><ProcessingMaterialDetails :materials="orderLinesById.get(row.order_line_id) || {}"><strong>{{ row.part_name }}</strong></ProcessingMaterialDetails></template>
        <template #cell-shape="{ row }">{{ tubeMaterialColumn(orderLinesById.get(row.order_line_id) || {}, 'shape') }}</template>
        <template #cell-dispatched_quantity="{ row }">{{ format(row.dispatched_quantity) }}</template>
          <template #cell-unit_price="{ row }">{{ formatOutsourcingMoney(orderLinesById.get(row.order_line_id)?.unit_price) }}</template>
          <template #cell-planned_amount="{ row }">{{ formatOutsourcingMoney(orderLinesById.get(row.order_line_id)?.planned_amount) }}</template>
        <template #cell-received="{ row }"><strong class="brand">{{ format(receivedValue(row)) }}</strong></template>
        <template #cell-difference="{ row }"><strong :class="{ brand: (difference(row) || 0) > 0 }">{{ format(difference(row)) }}</strong></template>
        <template #cell-reason="{ row }"><span class="cell-text" :title="row.reason">{{ (difference(row) || 0) > 0 ? row.reason : '—' }}</span></template>
        <template #cell-zone="{ row }">{{ zoneLabel(row) }}</template>
      </TubeOutsourcingDetailTable>
      <div class="d3-confirm-remark"><span class="muted">入库备注</span><p>{{ remark || '—' }}</p></div>
      <div class="notice warning d3-once-note"><strong>整单只登记一次。</strong> {{ totalReceived ? `仅实收大于0的部位按对应库区增加${receivedStage}公共库存。` : '本次实收全部为0，仅保存回货结果，不增加库存。' }}全部部位（含0{{ quantityUnit }}）共同结束，差额及原因保留；确认后不能追加回货或修改本次结果。</div>
    </div>
    <template #footer><div class="d3-confirm-footer"><div><span v-if="!warehouseWorkspace">计划加工金额 <strong>{{ formatOutsourcingMoney(order?.planned_amount) }}</strong> 元</span><span>实发 <strong>{{ format(totalSent) }}</strong> {{ quantityUnit }}</span><span>实收 <strong>{{ format(totalReceived) }}</strong> {{ quantityUnit }}</span><span>差额 <strong>{{ format(totalDifference) }}</strong> {{ quantityUnit }}</span></div><ElButton :disabled="saving" @click="dialog = ''">返回核对</ElButton><ElButton type="primary" :loading="saving" :disabled="!canEdit" @click="finishReceipt">{{ totalReceived ? '确认入库并结束' : '确认结束' }}</ElButton></div></template>
  </AppWindowDialog>

  <AppWindowDialog :model-value="dialog === 'warehouse'" title="切换目标仓库" :width="620" class="tube-coating-receipt-dialog" @update:model-value="closeDialog">
    <div class="d3-warehouse-confirm"><p>切换至<strong>{{ warehouses.find(item => item.id === pendingWarehouse)?.name }}</strong>后，将清除原库区选择。</p><p class="muted">已填写的实收{{ quantityUnit }}数、差额原因和备注全部保留。</p></div><template #footer><ElButton @click="dialog = ''; pendingWarehouse = ''">保留原仓库</ElButton><ElButton type="primary" @click="confirmWarehouseChange">切换仓库</ElButton></template>
  </AppWindowDialog>
</template>

<style scoped>
.tube-coating-receipt-page.is-embedded { height:auto; min-height:0; }
</style>
