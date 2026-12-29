<script setup lang="ts">
import { commonReceiptZones } from '@/utils/internalReceipt'
import { focusTableInputBelow } from '@/utils/tableInputFocus'
import { receiptQualitySuffix } from '@/utils/unifiedOutsourcingDisplay'
import { allocateTubeQuantity, groupPowderLines, powderPlanOverview } from '@/utils/powderGroups'
import { computed, nextTick, onBeforeUnmount, onMounted, provide, ref, shallowReactive, watch } from 'vue'
import { isAxiosError, isCancel } from 'axios'
import { ElMessage, type SelectInstance } from 'element-plus'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import MergedCell from '@/components/common/MergedCell.vue'
import { textSpans } from '@/utils/mergedCells'
import ReceiptSetInput from '@/components/inventory/ReceiptSetInput.vue'
import SewingColorQuantities from '@/components/workshop/SewingColorQuantities.vue'
import TubeOutsourcingPlanDetail from './TubeOutsourcingPlanDetail.vue'
import SewingGroupMaterials from './SewingGroupMaterials.vue'
import SewingGroupRecordDialog from './SewingGroupRecordDialog.vue'
import SewingProductSelect from './SewingProductSelect.vue'
import { fetchTubeOrder, findTubePlanRecordCorrection } from '@/api/tubeOutsourcing'
import { fetchSewingGroupMaterials, postSewingOperation } from '@/api/sewingPlanOperations'
import { fetchPrintOrder } from '@/api/cutPiecePrinting'
import { activeReceiptTip } from '@/composables/useReceiptSets'
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage'
import { isCuttingSource, noPrintingPiecesToReceive, sewingMemberLabel } from '@/utils/tubeOutsourcing'
import { createClientUuid } from '@/utils/clientUuid'
import type { SewingGroupCorrection, SewingGroupDispatch, SewingGroupReceipt, SewingGroupRecord, SewingOperation } from '@/types/sewingPlanOperations'
import type { TubeOrderDetail } from '@/types/tubeOutsourcing'

const props = defineProps<{ order: TubeOrderDetail; warehouse: boolean; entryAction?: string; blocked?: boolean; actionOnly?: boolean; readOnly?: boolean }>()
const emit = defineEmits<{ updated: [order: TubeOrderDetail]; refresh: []; cancel: []; closed: [] }>()
provide(activeReceiptTip, ref(''))
const ownerId = props.order.id
const groupId = props.order.sewing_group_id!
const owned = useIdentityOwnedStorage({storage:'local', key:uid => 'sewing-group-operation:v1:' + uid + ':' + groupId})
let alive = true, readSequence = 0
const current = () => alive && owned.isCurrent() && props.order.id === ownerId && props.order.sewing_group_id === groupId
const loading = ref(false), posting = ref(false), error = ref(''), operationError = ref('')
const pending = ref<SewingOperation | null>(null), storageFailed = ref(false), needsReload = ref(false)
let pendingRaw: string | null = null
const members = ref<TubeOrderDetail[]>([])
const detailProduct = ref(''), entryProduct = ref('')
const workshopFabric = computed(() => !props.warehouse && (props.order.sewing_inputs || props.order.screen_print_pieces))
const combinedPrint = computed(() => props.order.screen_print_pieces === true)
const entryIssue = ref<HTMLElement | null>(null)
const names = computed(() => new Map((props.order.sewing_products || []).map(p => [p.id, p])))
function name(planId: string) {
  const product = names.value.get(planId)
  return product ? sewingMemberLabel(product) : '产品资料不可用'
}
const mode = ref<'' | 'dispatch' | 'return'>('')
const date = ref(''), remark = ref(''), warehouseId = ref(''), warehouses = ref<{id: string; name: string}[]>([])
const receiptWarehouses = new Map<string,{id:string;name:string}[]>()
const selected = ref<SewingGroupRecord | null>(null)
const options = ref<Awaited<ReturnType<typeof fetchSewingGroupMaterials>> | null>(null)
const materialForm = ref<InstanceType<typeof SewingGroupMaterials> | null>(null)
const editors = shallowReactive(new Map<string,InstanceType<typeof TubeOutsourcingPlanDetail>>())
const entryColor = ref<SelectInstance>()
const colorFields = ref<HTMLElement>()
const colorCounts = ref<InstanceType<typeof SewingColorQuantities>>()
const selectedIds = ref<string[]>([])
const focusRequested = ref(false)
const dialogOpened = ref(false)
function setEditor(id: string, value: unknown) {
  if (value) editors.set(id,value as InstanceType<typeof TubeOutsourcingPlanDetail>)
  else editors.delete(id)
}
const sharedMaterials = computed(() => isCuttingSource(props.order.source_kind) && !props.order.screen_print_pieces)
const materialOptionsPending = computed(() => mode.value === 'dispatch' && sharedMaterials.value && !options.value)
const entryMembers = computed(() => members.value.filter(m => mode.value === 'dispatch'
  ? m.permissions.can_dispatch : m.permissions.can_receive && !noPrintingPiecesToReceive(m)))
const powder = computed(() => !isCuttingSource(props.order.source_kind))
const productBreakdown = ref(false)
const invalidPowderQuantities = new Map<string, string>()
const changingPowderSource = ref(false)
const powderSourcesLoading = computed(() => powder.value && (changingPowderSource.value || entryMembers.value.some(member => {
  const entries = editors.get(member.id)?.powderEntries
  return !entries || entries.length !== member.lines.length || entries.some(entry => entry.disabled)
})))
const powderDisplay = computed(() => powder.value && members.value.length ? { ...props.order, ...powderPlanOverview(members.value) } : undefined)
const powderMemberDetails = ref<HTMLDetailsElement | null>(null)
function showMemberEditors() {
  if (!powderMemberDetails.value) return
  powderMemberDetails.value.open = true
  powderMemberDetails.value.scrollIntoView({ block: 'start' })
}
const powderMoves = computed(() => groupPowderLines(entryMembers.value.flatMap(m => editors.get(m.id)?.powderEntries || []),
  e => e.line, e => JSON.stringify([e.location, e.pool, e.step])).map(items => {
  const first = items[0]!
  const sum = (read: (e: typeof first) => number) => items.reduce((n, e) => n + read(e), 0)
  const available = Math.min(sum(e => Math.floor(e.capacity / e.step) * e.step), ...items.map(e => e.poolLimit))
  const reason = available ? '' : [...new Set(items.map(e => e.metalReason).filter(Boolean))].join('；')
  return { items, first, total: sum(e => Number(e.row.quantity)), planned: sum(e => Number(e.line.quantity)),
    done: sum(e => e.done), remaining: sum(e => e.remaining), available, reason,
    locations: first.locations.filter(o => items.every(e => e.locations.some(v => v.id === o.id))) }
}))
type PowderMove = (typeof powderMoves.value)[number]
const receiptFactory = ({ first: { line } }: PowderMove) => `${line.factory_name} / ${line.expected_return_date}`
/** 喷塑颜色、加工厂、回货日期上下一样就合成一格；数量和来源一行一格 */
const powderSpans = computed(() => textSpans(powderMoves.value, [
  null, ['color', g => g.first.line.spray_color || ''],
  ...(mode.value === 'dispatch'
    ? [['factory', (g: PowderMove) => g.first.line.factory_name || ''] as const, ['date', (g: PowderMove) => g.first.line.expected_return_date || ''] as const]
    : [['factory', receiptFactory] as const]),
]))
function setMoveTotal(group: PowderMove, value: string) {
  operationError.value = ''
  const total = Number(value), step = group.first.step
  const id = group.first.line.id
  invalidPowderQuantities.delete(id)
  if (!/^\d*$/.test(value) || !Number.isSafeInteger(total) || total % step) {
    operationError.value = step === 1 ? '请填写整支数。' : '当前原管每根可切 ' + step + ' 支，请按整根发出。'
    invalidPowderQuantities.set(id, operationError.value); return
  }
  if (mode.value === 'dispatch' && total > group.available) {
    operationError.value = group.first.row.name + '：本次最多可发 ' + group.available + ' 支。'
    invalidPowderQuantities.set(id, operationError.value); return
  }
  const outstanding = group.items.map(e => Math.floor(e.remaining / step))
  let counts: number[]
  if (mode.value === 'return' && total > group.remaining) {
    const extra = allocateTubeQuantity(total - group.remaining, group.items.map(e => Number(e.line.quantity)))
    counts = outstanding.map((n, i) => n + extra[i]!)
  } else {
    const limits = group.items.map(e => Math.floor(e.capacity / step))
    counts = allocateTubeQuantity(total / step, outstanding).map((n, i) => Math.min(n, limits[i]!))
    const rest = total / step - counts.reduce((n, v) => n + v, 0)
    if (rest > 0) {
      const extra = allocateTubeQuantity(rest, limits.map((n, i) => n - counts[i]!))
      counts = counts.map((n, i) => n + extra[i]!)
    }
  }
  group.items.forEach((e, i) => { e.row.quantity = counts[i] ? String(counts[i]! * step) : '' })
}
async function setMoveLocation(group: PowderMove, id: string) {
  invalidPowderQuantities.delete(group.first.line.id)
  changingPowderSource.value = true
  try { for (const entry of group.items) await entry.changeLocation(id) }
  finally { changingPowderSource.value = false }
}
const detailProducts = computed(() => members.value.map(m => ({ id: m.id, label: name(m.id) })))
const entryProducts = computed(() => entryMembers.value.map(m => ({
  id: m.id, label: name(m.id),
  filled: powder.value && mode.value === 'return' ? undefined : editors.get(m.id)?.hasEntryQuantity === true,
})))
// 保留暂时取消的颜色草稿，但只校验、提交本次选中的款色。喷塑仍按整单分配。
const selectedMembers = computed(() => powder.value ? entryMembers.value
  : entryMembers.value.filter(member => selectedIds.value.includes(member.id)))
const singleEditor = computed(() => selectedMembers.value.length === 1 ? editors.get(selectedMembers.value[0]!.id) : undefined)
const sewingReceipt = computed(() => mode.value === 'return' && !combinedPrint.value
  && (props.order.sewing_inputs || props.order.craft_name === '车缝'))
const sewingZone = ref('')
const sewingZones = computed(() => commonReceiptZones(selectedMembers.value.map(({id}) => editors.get(id)?.receiptZones || [])))
watch(sewingZones, zones => {
  if (!sewingReceipt.value || zones.some(item => item.id === sewingZone.value)) return
  sewingZone.value = zones.length === 1 ? zones[0]!.id : ''
})
const colorLabels = computed(() => {
  const labels = new Map<string, string>()
  for (const {id} of selectedMembers.value) {
    const product = names.value.get(id)!
    const color = product.product_color_display || product.product_name
    const repeated = entryMembers.value.some(other => other.id !== id && names.value.get(other.id)?.product_color_display === product.product_color_display)
    labels.set(id, repeated ? color + '（第' + product.line_number + '行）' : color)
  }
  return labels
})
const orderCounts = computed(() => new Map(selectedMembers.value.map(member => [member.id, member.quantity])))
const units = computed(() => new Map(selectedMembers.value.map(({id}) => [id, '套'])))
const counts = computed(() => Object.fromEntries(selectedMembers.value.map(({id}) => [id, editors.get(id)?.setCount || ''])))
const disabledIds = computed(() => new Set(selectedMembers.value.filter(({id}) => !editors.get(id)?.canFillSets).map(m => m.id)))
const showCounts = computed(() => !powder.value && selectedMembers.value.length > disabledIds.value.size)
const entryInvalid = computed(() => !powder.value && (selectedMembers.value.some(({id}) => editors.get(id)?.setError)
  || (sewingReceipt.value && !sewingZone.value)
  || (!selectedMembers.value.length && !(mode.value === 'dispatch' && options.value?.material_rows.length))))
function changeCounts(values: Record<string,string>) {
  for (const {id} of selectedMembers.value) {
    const editor = editors.get(id)
    if (editor && values[id] !== undefined && editor.setCount !== values[id]) editor.changeSets(values[id])
  }
}
function pickColors(ids: string[]) {
  selectedIds.value = ids
  operationError.value = ''
  if (entryColor.value?.expanded && ids.length === entryProducts.value.length) entryColor.value.toggleMenu()
}
// 列表直达时弹窗可能先于产品加载完成。从详情进入时则要等弹窗获取焦点。
watch([dialogOpened, entryColor, mode], ([opened, picker, action]) => {
  if (!opened || !action || powder.value) return
  if (picker) {
    picker.focus()
    if (!picker.expanded) picker.toggleMenu()
  } else if (entryMembers.value.length === 1) singleEditor.value?.focusEntryQuantity()
}, { flush: 'post' })
watch([focusRequested, () => selectedMembers.value.every(({id}) => editors.get(id)?.setsReady)], ([requested, ready]) => {
  if (!requested || !ready) return
  focusRequested.value = false
  if (!mode.value || powder.value || !selectedMembers.value.length || entryColor.value?.expanded) return
  if (colorCounts.value) return void colorCounts.value.focusEntry()
  const input = colorFields.value?.querySelector<HTMLInputElement>('.entry-set-count input:enabled')
  if (input) { input.focus(); input.select() }
  else editors.get(selectedMembers.value[0]!.id)?.focusEntryQuantity()
}, { flush: 'post' })
const activeMember = computed(() => members.value.find(m => m.id === detailProduct.value))
const printedTransfers = computed(() => combinedPrint.value ? members.value.flatMap(member =>
  (member.transferred_records || []).flatMap(record => record.lines.map(line => ({
    record, line, product: name(member.id), key: member.id + ':' + record.id + ':' + line.component_identity,
  })))) : [])
const records = computed(() => props.order.group_records || [])
const locked = computed(() => !current() || props.blocked || props.readOnly || !props.warehouse || loading.value || posting.value || storageFailed.value || Boolean(pending.value) || needsReload.value)
const canDispatch = computed(() => members.value.some(m => m.permissions.can_dispatch))
const canReceive = computed(() => members.value.some(m => m.permissions.can_receive && !noPrintingPiecesToReceive(m)))
const recordSections = computed(() => [
  { action: 'dispatch' as const, title: '实际外发记录', button: '材料发出', number: '外发单号', date: '外发日期',
    allowed: canDispatch.value, rows: records.value.filter(r => r.record_kind === 'DISPATCH') },
  { action: 'return' as const, title: '实际入库记录', button: '外发入库', number: '入库单号', date: '入库日期',
    allowed: canReceive.value, rows: records.value.filter(r => r.record_kind === 'RECEIPT') },
])

function representative(kind: 'DISPATCH' | 'RECEIPT', correction = false) {
  const allowed = (m: TubeOrderDetail) => kind === 'DISPATCH'
    ? m.permissions.can_dispatch && (!correction || m.permissions.can_correct_dispatch === true)
    : m.permissions.can_receive && (!correction || m.permissions.can_correct_receive === true)
  return (allowed(props.order) ? props.order : members.value.find(allowed))
}
function errorMessage(cause: unknown, fallback: string) {
  if (isAxiosError(cause)) {
    const data = cause.response?.data
    return data?.error?.message || (typeof data?.detail === 'string' ? data.detail : fallback)
  }
  return cause instanceof Error ? cause.message : fallback
}
function readMember(id: string) {
  return props.readOnly && props.order.screen_print_pieces ? fetchPrintOrder(id) : fetchTubeOrder(id, props.warehouse)
}
async function loadMembers() {
  if (!current()) return false
  const sequence = ++readSequence
  loading.value = true; error.value = ''
  try {
    const visible = props.order.sewing_products || []
    if (!visible.length) throw new Error('该外发单没有可查看的产品。')
    const result = await Promise.all(visible.map(m => m.id === ownerId ? props.order : readMember(m.id)))
    if (!current() || sequence !== readSequence) return false
    if (result.some((m,i) => m.id !== visible[i]!.id || m.sewing_group_id !== groupId)) throw new Error('产品所属外发单已变化，请刷新。')
    members.value = result
    if (!result.some(member => member.id === detailProduct.value)) detailProduct.value = result[0]!.id
    if (mode.value && !entryMembers.value.some(member => member.id === entryProduct.value)) entryProduct.value = entryMembers.value[0]?.id || ''
    return true
  } catch (cause) {
    if (current() && sequence === readSequence && !isCancel(cause)) error.value = errorMessage(cause,'产品明细加载失败。')
    return false
  } finally { if (current() && sequence === readSequence) loading.value = false }
}
async function refresh() {
  if (!current() || posting.value) return
  try {
    const detail = await readMember(ownerId)
    if (!current()) return
    if (needsReload.value) {
      selected.value = null
      mode.value = ''
      operationError.value = ''
    }
    needsReload.value = false
    emit('updated',detail)
  } catch (cause) { if (current() && !isCancel(cause)) error.value = errorMessage(cause,'刷新总单失败。') }
}
function updateMember(detail: TubeOrderDetail) {
  if (!current() || detail.sewing_group_id !== groupId) return
  members.value = members.value.map(m => m.id === detail.id ? detail : m)
  if (!mode.value) void refresh()
}
async function open(action: 'dispatch' | 'return') {
  if (locked.value || (action === 'dispatch' ? !canDispatch.value : !canReceive.value)) return
  productBreakdown.value = false
  sewingZone.value = ''
  invalidPowderQuantities.clear()
  mode.value = action; operationError.value = ''; remark.value = ''; options.value = null; warehouseId.value = ''; warehouses.value = []
  entryProduct.value = entryMembers.value.some(member => member.id === detailProduct.value)
    ? detailProduct.value : entryMembers.value[0]?.id || ''
  selectedIds.value = entryMembers.value.length === 1 || !props.actionOnly ? [entryProduct.value] : []
  focusRequested.value = false
  receiptWarehouses.clear()
  const now = new Date()
  date.value = [now.getFullYear(),String(now.getMonth()+1).padStart(2,'0'),String(now.getDate()).padStart(2,'0')].join('-')
  if (action === 'dispatch' && sharedMaterials.value) {
    try {
      const materials = await fetchSewingGroupMaterials(representative('DISPATCH')!.id)
      if (current() && mode.value === action) options.value = materials
    } catch (cause) { if (current() && mode.value === action && !isCancel(cause)) operationError.value = errorMessage(cause,'整单辅料加载失败，请重新打开。') }
  }
}
function storeWarehouses(planId: string, allowed: {id:string;name:string}[], preferred: string) {
  if (!current() || mode.value !== 'return') return
  receiptWarehouses.set(planId,allowed)
  warehouses.value = Array.from(new Map(Array.from(receiptWarehouses.values()).flat().map(w => [w.id,w])).values())
  if (!warehouseId.value) warehouseId.value = preferred
}
function close() {
  if (posting.value) return
  mode.value = ''; selected.value = null; operationError.value = ''
  if (props.actionOnly) emit('closed')
}
function remember(action: SewingOperation) {
  if (owned.read() !== null) throw new Error('该总单已有待核对的提交，请重新打开核对。')
  const raw = JSON.stringify(action)
  owned.write(raw); pendingRaw = raw; pending.value = action
}
function clearPending() {
  if (pendingRaw === null || !owned.removeIfUnchanged(pendingRaw)) {
    storageFailed.value = true
    throw new Error('本地待核对记录已变化，请重新打开核对原请求。')
  }
  pendingRaw = null; pending.value = null
}
function contains(detail: TubeOrderDetail, action: SewingOperation) {
  if (detail.sewing_group_id !== groupId || detail.id !== action.planId) return false
  const id = action.payload.client_request_id
  if (action.kind === 'CORRECTION') return detail.record_correction?.client_request_id === id
    && detail.record_correction.record_id === action.payload.record_id && detail.record_correction.operation === action.payload.operation
  return detail.group_records?.some(r => r.client_request_id === id && r.record_kind === action.kind)
}
async function finish(detail: TubeOrderDetail, action: SewingOperation) {
  if (!contains(detail,action)) throw new Error('未找到本次请求对应的整单凭证，请核对原请求。')
  const visible = detail.id === ownerId ? detail : await readMember(ownerId)
  if (!current()) return
  if (visible.id !== ownerId || visible.sewing_group_id !== groupId) throw new Error('本次提交已保存，请重新核对当前外发单。')
  clearPending()
  finished.value = action.kind !== 'CORRECTION'
  operationError.value = ''; mode.value = ''; selected.value = null
  ElMessage.success(action.kind === 'DISPATCH' ? '已登记整单材料发出。' : action.kind === 'RECEIPT' ? '已登记本次入库。' : '已更正本次凭证。')
  emit('updated',visible)
  if (props.actionOnly) emit('closed')
}
async function checkPending() {
  const action = pending.value
  if (!action || !current() || posting.value) return
  if (action.requestConflict) { operationError.value = '请求编号已用于其他内容，请核对原凭证后处理。'; return }
  posting.value = true
  try {
    const detail = action.kind === 'CORRECTION' ? await findTubePlanRecordCorrection(action.planId,action.payload.client_request_id,true) : await fetchTubeOrder(action.planId,true)
    if (current()) await finish(detail,action)
  } catch (cause) { if (current() && !isCancel(cause)) operationError.value = errorMessage(cause,'本次结果尚未查到，可按原请求重试。') }
  finally { if (current()) posting.value = false }
}
async function send(action: SewingOperation) {
  if (!current() || posting.value || props.readOnly || !props.warehouse || storageFailed.value) return
  if (action.requestConflict) return
  posting.value = true; operationError.value = ''
  let responseReceived = false
  try {
    if (!pending.value) remember(action)
    const result = await postSewingOperation(action.planId,action)
    responseReceived = true
    if (current()) await finish(result,action)
  } catch (cause) {
    if (!current() || isCancel(cause)) return
    const status = isAxiosError(cause) ? cause.response?.status : undefined
    if (responseReceived || status === 403 || status === 404) {
      operationError.value = errorMessage(cause,'暂时无法核对提交结果。') + ' 已保留原请求，请核对本次提交。'
      return
    }
    if (isAxiosError(cause) && cause.response?.data?.error?.code === 'IDEMPOTENCY_CONFLICT' && pending.value) {
      try {
        if (owned.read() !== pendingRaw) throw new Error('本地待核对请求已变化。')
        const conflict = { ...pending.value, requestConflict:true }
        const raw = JSON.stringify(conflict)
        owned.write(raw); pendingRaw = raw; pending.value = conflict
      } catch (failure) { storageFailed.value = true; operationError.value = errorMessage(failure,'无法保存冲突状态。'); return }
    } else if (status && [400,409,412,428].includes(status)) {
      try { clearPending() } catch (failure) { operationError.value = errorMessage(failure,'请求记录读取失败。'); return }
      if (status !== 400) needsReload.value = true
    }
    operationError.value = errorMessage(cause,'本次提交结果未知，请按原请求核对。')
  } finally { if (current()) posting.value = false }
}
// 新前端的操作引导按这份状态说明还差什么，只读不改
const finished = ref(false)
const entryState = computed(() => {
  const receiving = mode.value === 'return'
  const states = powder.value ? [] : selectedMembers.value.flatMap(member => {
    const state = editors.get(member.id)?.entryState
    return state ? [{ member, state }] : []
  })
  const several = selectedMembers.value.length > 1
  return {
    mode: mode.value === 'dispatch' ? 'DISPATCH' : receiving ? 'RECEIPT' : '',
    busy: Boolean(loading.value || posting.value || powderSourcesLoading.value || materialOptionsPending.value || states.some(({ state }) => state.busy)),
    finished: finished.value, pending: Boolean(pending.value || needsReload.value),
    blocked: mode.value ? error.value : error.value || '当前没有可办理的产品，请核对单据状态及岗位权限。', issue: operationError.value,
    colors: !powder.value && entryProducts.value.length > 1
      ? { label: receiving ? '入库产品颜色' : '材料发出产品颜色', count: selectedIds.value.length } : undefined,
    missing: [...new Set([
      ...(receiving && !warehouseId.value ? ['入库仓库'] : []),
      ...(sewingReceipt.value && !sewingZone.value ? ['入库库区'] : []),
      ...states.flatMap(({ state }) => state.missing),
    ])],
    perLineSources: powder.value || states.some(({ state }) => state.perLineSources),
    filled: powder.value ? powderMoves.value.some(move => move.total > 0) : states.some(({ state }) => state.filled),
    rows: powder.value
      ? powderMoves.value.map(move => ({ id: move.first.line.id, name: [move.first.row.name, move.first.line.spray_color].filter(Boolean).join(' '),
        quantity: move.total ? String(move.total) : '', unit: '支', missing: '', invalid: false }))
      : states.flatMap(({ member, state }) => state.rows.map(row => ({ ...row, id: member.id + ':' + row.id,
        name: several ? name(member.id) + ' ' + row.name : row.name }))),
  }
})
defineExpose({ entryState })
async function submit() {
  if (locked.value || powderSourcesLoading.value || entryInvalid.value || !mode.value) return
  const invalid = powderMoves.value.map(g => invalidPowderQuantities.get(g.first.line.id)).find(Boolean)
  if (invalid) { operationError.value = invalid; return }
  operationError.value = ''
  try {
    if (!date.value) throw new Error('请选择业务日期。')
    const productsToSend: SewingGroupDispatch['products'] = [], productsToReceive: SewingGroupReceipt['products'] = []
    for (const member of selectedMembers.value) {
      const editor = editors.get(member.id)
      const entry = editor?.prepareEntry(sewingReceipt.value ? sewingZone.value : undefined)
      if (!entry || entry.error !== undefined) {
        entryProduct.value = member.id
        if (editor?.sewingFieldIssue) return
        productBreakdown.value = true
        throw new Error(name(member.id) + '：' + (entry?.error || '请等待产品资料加载完成。'))
      }
      if (entry.batches?.length) productsToSend.push({plan_id:member.id,batches:entry.batches})
      if (entry.lines?.length) productsToReceive.push({plan_id:member.id,lines:entry.lines})
    }
    const handler = representative(mode.value === 'dispatch' ? 'DISPATCH' : 'RECEIPT')
    if (!handler) throw new Error('当前没有可办理的产品。')
    const common = {client_request_id:createClientUuid(),remark:remark.value.trim()}
    if (mode.value === 'dispatch') {
      if (materialOptionsPending.value) throw new Error('请先加载整单辅料。')
      const materials = materialForm.value ? materialForm.value.collect() : []
      if (materials === null) return
      if (!productsToSend.length && !materials.length) throw new Error('请填写本次实际发出数量。')
      if (materials.length && productsToSend.some(p => p.batches.some(b => b.source_kind === 'PROCESSOR'))) throw new Error('加工点直送与整单辅料请分次登记。')
      await send({kind:'DISPATCH',planId:handler.id,etag:handler.etag,payload:{...common,actual_dispatch_date:date.value,products:productsToSend,materials}})
    } else {
      if (!productsToReceive.length || !warehouseId.value) throw new Error('请填写实收数量并选择入库仓库。')
      await send({kind:'RECEIPT',planId:handler.id,etag:handler.etag,payload:{...common,receipt_date:date.value,warehouse_id:warehouseId.value,products:productsToReceive}})
    }
  } catch (cause) {
    if (!current() || isCancel(cause)) return
    operationError.value = errorMessage(cause,'请核对填写内容。')
    await nextTick()
    entryIssue.value?.focus()
  }
}
function correct(payload: SewingGroupCorrection) {
  if (locked.value || !selected.value?.can_correct || selected.value.id !== payload.record_id) return
  const handler = representative(payload.record_kind,true)
  if (handler) void send({kind:'CORRECTION',planId:handler.id,etag:handler.etag,payload})
}
function openRecord(record: SewingGroupRecord) { if (current()) { selected.value = record; operationError.value = '' } }
const receiptStatuses = computed(() => new Map(members.value.flatMap(member =>
  (member.receipt_records || []).map(row => [row.id, row.quality_status] as const))))
function labelProducts(record: SewingGroupRecord) {
  const labels = record.products.map(product => name(product.plan_id) + receiptQualitySuffix(
    record.record_kind === 'RECEIPT' ? receiptStatuses.value.get(product.record_id) : undefined))
  return [...new Set(labels)].join('、') || '仅共用辅料'
}
watch(() => props.order, async () => {
  if (await loadMembers() && props.actionOnly && !pending.value && !mode.value && !needsReload.value &&
    (props.entryAction === 'dispatch' || props.entryAction === 'return')) await open(props.entryAction)
})
onMounted(async () => {
  if (!await loadMembers() || !current()) return
  if (props.warehouse && !props.readOnly) {
    try {
      const raw = owned.read()
      if (raw !== null) {
        const action = JSON.parse(raw) as SewingOperation
        if (!['DISPATCH','RECEIPT','CORRECTION'].includes(action.kind) || typeof action.planId !== 'string' || !action.planId || !action.etag || !action.payload?.client_request_id) throw new Error('本地待核对请求不完整。')
        pendingRaw = raw; pending.value = action
        await checkPending(); return
      }
    } catch (cause) { if (current()) { storageFailed.value = true; error.value = errorMessage(cause,'本地请求无法读取。') }; return }
    if (props.entryAction === 'dispatch' || props.entryAction === 'return') await open(props.entryAction)
  }
})
onBeforeUnmount(() => { alive = false; readSequence++ })
</script>

<template>
  <div v-if="!actionOnly && current()" class="sewing-group-detail">
    <section v-if="error" class="panel">
      <ElAlert :title="error" type="warning" :closable="false" />
      <ElButton :disabled="loading || posting" @click="refresh">刷新总单</ElButton>
    </section>
    <p v-else-if="!activeMember && loading" role="status">正在读取产品明细…</p>
    <template v-else-if="activeMember">
      <TubeOutsourcingPlanDetail v-if="powderDisplay" :order="powderDisplay" :status-label="powderDisplay.statusLabel" :warehouse="warehouse"
        group-member read-only :blocked="Boolean(blocked || loading || posting)" @refresh="refresh">
        <template #group-actions>
          <ElButton v-if="!warehouse && !readOnly && members.some(member => member.permissions.can_edit_quantity)" :disabled="blocked || loading || posting" @click="showMemberEditors">编辑计划数量</ElButton>
          <ElButton v-if="!warehouse && !readOnly && order.permissions.can_cancel" :disabled="blocked || loading || posting" @click="emit('cancel')">取消委外总单</ElButton>
        </template>
      </TubeOutsourcingPlanDetail>
      <details v-if="powder" ref="powderMemberDetails" class="powder-members">
        <summary>各款明细（{{ members.length }} 款）</summary>
        <section v-for="member in members" :key="member.id" class="group-member" :aria-label="name(member.id)">
          <TubeOutsourcingPlanDetail :order="member" :warehouse="warehouse" group-member :read-only="readOnly"
            :blocked="Boolean(blocked || posting)" @updated="updateMember" @refresh="refresh">
            <template #product-select><span>{{ name(member.id) }}</span></template>
          </TubeOutsourcingPlanDetail>
        </section>
      </details>
      <section v-else class="group-member" :aria-label="combinedPrint ? '丝印合单明细' : workshopFabric ? '车缝合单明细' : name(activeMember.id)">
        <TubeOutsourcingPlanDetail :key="activeMember.id" :order="activeMember" :warehouse="warehouse" group-member :print-members="combinedPrint && !workshopFabric ? members : undefined" :workshop-members="workshopFabric ? members : undefined"
          :read-only="readOnly" :blocked="Boolean(blocked || posting)" @updated="updateMember" @refresh="refresh">
          <template #product-select>
            <SewingProductSelect v-if="!combinedPrint && !workshopFabric" v-model="detailProduct" :products="detailProducts" label="详情产品颜色" />
          </template>
          <template #group-actions>
            <ElButton v-if="!warehouse && !readOnly && order.permissions.can_cancel" :disabled="loading || posting" @click="emit('cancel')">取消委外总单</ElButton>
          </template>
        </TubeOutsourcingPlanDetail>
      </section>
      <section v-for="section in recordSections" :key="section.action" class="panel">
        <div class="section-heading"><h2>{{ section.title }} · {{ section.rows.length }} 次</h2>
          <ElButton v-if="warehouse && section.allowed" type="primary" :disabled="locked" @click="open(section.action)">{{ section.button }}</ElButton>
        </div>
        <div class="tube-detail-table-wrap"><table class="tube-detail-table">
          <thead><tr><th>{{ section.number }}</th><th>{{ section.date }}</th><th>产品</th><th v-if="section.action === 'dispatch' && sharedMaterials">整单辅料</th><th>操作</th></tr></thead>
          <tbody><tr v-for="record in section.rows" :key="record.id"><td>{{ record.record_number }}</td><td>{{ record.business_date }}</td>
            <td>{{ labelProducts(record) }}</td><td v-if="section.action === 'dispatch' && sharedMaterials">{{ record.materials.map(m => m.name + ' ' + m.quantity + ' ' + m.unit).join('、') || '—' }}</td>
            <td><ElButton link type="primary" :disabled="loading || posting" @click="openRecord(record)">查看明细</ElButton></td></tr>
            <tr v-if="!section.rows.length"><td :colspan="section.action === 'dispatch' && sharedMaterials ? 5 : 4" class="empty-cell">{{ section.action === 'dispatch' ? '尚未登记实际外发' : '尚未登记入库' }}</td></tr>
          </tbody>
        </table></div>
      </section>
      <section v-if="printedTransfers.length" class="panel">
        <h2>丝印厂直送车缝厂记录</h2>
        <div class="tube-detail-table-wrap"><table class="tube-detail-table">
          <thead><tr><th>产品及颜色</th><th>裁片</th><th>直送数量</th><th>发出日期</th><th>车缝总单号</th><th>发料单号</th><th>来源丝印厂</th><th>目的车缝厂</th><th>经办人</th></tr></thead>
          <tbody><tr v-for="{ record, line, product, key } in printedTransfers" :key="key">
            <td>{{ product }}</td><td>{{ line.part_name }}</td><td>{{ line.quantity }} {{ line.unit }}</td><td>{{ record.actual_dispatch_date }}</td><td>{{ record.sewing_plan_number }}</td><td>{{ record.order_number }}</td><td>{{ line.source_factory_name }}</td><td>{{ line.factory_name }}</td><td>{{ record.actor_name }}</td>
          </tr></tbody>
        </table></div>
      </section>
    </template>
  </div>
  <SewingGroupRecordDialog v-if="selected && current() && !pending && !needsReload" :key="selected.id" :record="selected" :members="members" :order="order" :warehouse-view="warehouse" :warehouse="Boolean(warehouse && !readOnly && representative(selected.record_kind,true))" :busy="posting" :issue="operationError" @close="close" @correct="correct" />
  <AppWindowDialog :model-value="Boolean(mode || pending || needsReload || (actionOnly && !selected))" :fullscreen="Boolean(mode)" :width="pending ? 760 : 1800" class="tube-outsourcing-detail-dialog plan-action-dialog" :title="pending ? '核对整单提交结果' : mode === 'return' ? '外发入库' : '材料发出'" :close-on-click-modal="!posting" :close-on-press-escape="!posting" :show-close="!posting" @update:model-value="v => !v && close()"
    @opened="dialogOpened = true" @close="dialogOpened = false">
    <div v-if="current()"><p><strong>生产任务单号 {{ order.task_number }}</strong> · {{ order.order_number }} · {{ order.craft_name }}</p>
      <div v-if="error || operationError" ref="entryIssue" tabindex="-1"><ElAlert :title="error || operationError" type="warning" :closable="false" /></div>
      <p v-if="pending">{{ pending.requestConflict ? '请求编号已用于其他内容，请根据原始凭证人工核对。' : '上次提交尚待核对，请核对原请求的保存结果。' }}</p>
      <p v-else-if="needsReload">订单或库存已变化，请刷新资料后重新核对。</p>
      <p v-else-if="loading">正在读取产品明细…</p>
      <p v-else-if="!mode && !error">当前没有可办理的产品，请核对单据状态及岗位权限。</p>
      <section v-if="mode && !error" v-show="!pending && !needsReload"
        @keydown.down.enter="(!powder || mode === 'dispatch') && focusTableInputBelow($event, 'table input[inputmode]')">
        <div class="plan-fields" :class="{ 'sewing-receipt-fields': sewingReceipt }">
          <div v-if="!powder" ref="colorFields" class="form-field"><span>产品颜色</span>
            <div class="entry-color-controls">
              <ElSelect v-if="entryProducts.length > 1" ref="entryColor" :model-value="selectedIds" multiple collapse-tags collapse-tags-tooltip
                filterable :reserve-keyword="false" default-first-option placeholder="请选择颜色" :disabled="posting"
                :aria-label="mode === 'return' ? '入库产品颜色' : '材料发出产品颜色'"
                @change="pickColors" @visible-change="focusRequested = !$event">
                <ElOption v-for="product in entryProducts" :key="product.id" :value="product.id" :label="product.label">
                  <span class="product-choice"><span>{{ product.label }}</span><small>{{ product.filled ? '已填写' : '未填写' }}</small></span>
                </ElOption>
                <template #footer><ElButton type="primary" link @click="entryColor?.toggleMenu()">完成选择</ElButton></template>
              </ElSelect>
              <SewingProductSelect v-else v-model="entryProduct" :products="entryProducts" label="产品颜色" />
              <SewingColorQuantities v-if="showCounts && selectedMembers.length > 1" ref="colorCounts"
                :group="mode === 'dispatch' ? '材料发出' : '外发入库'" :colors="colorLabels" :units="units" :order-counts="orderCounts" :model-value="counts"
                :disabled="posting" :disabled-ids="disabledIds" @update:model-value="changeCounts" />
              <div v-else-if="showCounts && singleEditor" class="entry-set-count" @keydown.down.enter.prevent="singleEditor?.focusEntryQuantity()">
                <ReceiptSetInput :model-value="singleEditor.setCount" :error="singleEditor.setError" :disabled="posting"
                  :hint="mode === 'dispatch' ? '按订单套数和单个用量填写本次发出数量' : undefined" @update:model-value="singleEditor?.changeSets($event)" />
              </div>
            </div>
          </div>
          <label class="form-field"><span>{{ mode === 'dispatch' ? '实际发出日期' : '入库日期' }}</span><ElDatePicker v-model="date" type="date" value-format="YYYY-MM-DD" :disabled="posting" aria-label="业务日期" /></label>
          <label v-if="mode === 'return'" class="form-field"><span>入库仓库</span><ElSelect v-model="warehouseId" :disabled="posting" aria-label="入库仓库"><ElOption v-for="w in warehouses" :key="w.id" :label="w.name" :value="w.id" /></ElSelect></label>
          <label v-if="sewingReceipt" class="form-field"><span>入库库区</span>
            <ElSelect v-model="sewingZone" aria-label="入库库区" :disabled="posting || !sewingZones.length"
              :placeholder="!selectedMembers.length ? '请先选择颜色' : !warehouseId ? '请先选择仓库' : sewingZones.length ? '请选择库区' : '暂无共同可用库区'">
              <ElOption v-for="item in sewingZones" :key="item.id" :value="item.id" :label="item.name" />
            </ElSelect>
          </label>
          <div v-if="powder && productBreakdown" class="form-field"><span>产品颜色</span>
            <SewingProductSelect v-model="entryProduct" :products="entryProducts" :disabled="posting" :label="mode === 'return' ? '入库产品颜色' : '材料发出产品颜色'" />
          </div>
        </div>
        <div v-if="powder" v-loading="powderSourcesLoading" class="tube-detail-table-wrap">
          <table class="tube-detail-table" :class="{ 'powder-dispatch': mode === 'dispatch' }" @keydown.down.enter="mode === 'return' && focusTableInputBelow($event)">
            <thead><tr>
              <th>部位</th><th class="powder-spec">规格 / 壁厚 / 下料长</th><th>喷塑颜色</th>
              <template v-if="mode === 'dispatch'"><th class="powder-factory">加工厂</th><th>预计回货</th></template>
              <th v-else>加工厂 / 预计回货</th>
              <th>计划支数</th><th>{{ mode === 'dispatch' ? '已发' : '已入' }}</th><th>{{ mode === 'dispatch' ? '可发' : '计划待收' }}</th>
              <th class="powder-quantity">{{ mode === 'dispatch' ? '本次发出（支）' : '本次入库（支）' }}</th>
              <th class="powder-source">{{ mode === 'dispatch' ? '发料来源' : '入库库区' }}</th>
            </tr></thead>
            <tbody><tr v-for="(g, index) in powderMoves" :key="g.first.line.id">
              <td>{{ g.first.row.name }}</td><td>{{ g.first.line.powder_specification || g.first.line.specification }} / {{ g.first.line.thickness }} / {{ g.first.line.cutting_length_mm }} mm</td>
              <MergedCell :span="powderSpans[index]?.color">{{ g.first.line.spray_color }}</MergedCell>
              <template v-if="mode === 'dispatch'">
                <MergedCell :span="powderSpans[index]?.factory" :title="g.first.line.factory_name">{{ g.first.line.factory_name }}</MergedCell><MergedCell :span="powderSpans[index]?.date">{{ g.first.line.expected_return_date }}</MergedCell>
              </template>
              <MergedCell v-else :span="powderSpans[index]?.factory">{{ receiptFactory(g) }}</MergedCell>
              <td>{{ g.planned }}</td><td>{{ g.done }}</td><td>{{ mode === 'dispatch' ? g.available : g.remaining }}</td>
              <td :title="g.reason || undefined">
                <input class="powder-total" type="text" :value="g.total ? String(g.total) : ''" inputmode="numeric"
                  :placeholder="g.reason" :aria-description="g.reason || undefined" :disabled="posting || powderSourcesLoading || Boolean(g.reason && !g.total)"
                  :aria-label="g.first.row.name + '本次合计支数'" @change="setMoveTotal(g,($event.target as HTMLInputElement).value)" />
              </td>
          <td><ElSelect :model-value="g.first.location" :disabled="posting || powderSourcesLoading" placeholder="选择来源或库区" @change="setMoveLocation(g,$event)"><ElOption v-for="o in g.locations" :key="o.id" :value="o.id" :label="o.name" /></ElSelect></td></tr></tbody>
        </table><ElButton link @click="productBreakdown = !productBreakdown">{{ productBreakdown ? '收起各款明细' : '查看或调整各款分配' }}</ElButton></div>
        <div v-if="combinedPrint" v-show="selectedMembers.length" class="tube-detail-table-wrap" :inert="posting || undefined">
          <table class="tube-detail-table print-entry-table">
            <thead><tr><th>产品及颜色</th><th>所属部位</th><th>裁片</th><th>规格</th><th>加工厂</th>
              <th v-if="mode === 'dispatch'" class="num">需要外发</th><th class="num">{{ mode === 'dispatch' ? '累计实发' : '累计回仓' }}</th>
              <th v-if="mode === 'dispatch'" class="num">剩余待发</th><th class="num">{{ mode === 'dispatch' ? '可外发数量' : '丝印厂待交' }}</th>
              <th class="num">{{ mode === 'dispatch' ? '本次发出' : '本次收回' }}</th><th>{{ mode === 'dispatch' ? '来源 / 库区' : '入库库区' }}</th></tr></thead>
            <TubeOutsourcingPlanDetail v-for="member in entryMembers" :key="mode + member.id" :ref="v => setEditor(member.id,v)"
              :order="member" warehouse action-only group-entry :print-entry-label="name(member.id)" :entry-hidden="!selectedIds.includes(member.id)" :entry-action="mode" :group-warehouse="warehouseId"
              @updated="updateMember" @warehouses="(list,preferred) => storeWarehouses(member.id,list,preferred)" />
          </table>
        </div>
        <fieldset v-for="member in (combinedPrint ? [] : entryMembers)" v-show="powder ? productBreakdown && member.id === entryProduct : selectedIds.includes(member.id)" :key="mode + member.id"
          class="group-entry" :aria-label="name(member.id)" :disabled="posting" :inert="posting || (powder ? !productBreakdown || member.id !== entryProduct : !selectedIds.includes(member.id)) || undefined">
          <legend v-if="!powder && selectedMembers.length > 1">{{ name(member.id) }}</legend>
          <TubeOutsourcingPlanDetail :ref="v => setEditor(member.id,v)" :order="member" warehouse action-only group-entry :entry-action="mode" :group-warehouse="warehouseId" @updated="updateMember" @warehouses="(list,preferred) => storeWarehouses(member.id,list,preferred)" />
        </fieldset>
        <SewingGroupMaterials v-if="mode === 'dispatch' && options" ref="materialForm" :options="options.material_rows" :factories="options.factories" :records="records" :disabled="posting" />
        <label class="form-field"><span>备注（选填）</span><ElInput v-model="remark" type="textarea" :rows="2" :maxlength="2000" :disabled="posting" aria-label="整单收发备注" /></label>
      </section>
    </div><ElAlert v-else title="当前身份已变化，请重新打开委外单。" type="warning" :closable="false" />
    <template #footer><ElButton :disabled="posting" @click="close">关闭</ElButton>
      <template v-if="pending && current() && !storageFailed"><ElButton v-if="!pending.requestConflict" :loading="posting" @click="checkPending">核对本次提交</ElButton><ElButton v-if="!pending.requestConflict" :disabled="posting" @click="send(pending)">按原请求重试</ElButton></template>
      <ElButton v-else-if="needsReload || error" :disabled="posting || !current()" @click="refresh">刷新总单</ElButton>
      <ElButton v-else-if="mode" type="primary" :loading="posting" :disabled="locked || powderSourcesLoading || materialOptionsPending || entryInvalid" @click="submit">{{ mode === 'dispatch' ? '确认材料发出' : '确认入库' }}</ElButton>
    </template>
  </AppWindowDialog>
</template>
<style scoped>
.sewing-group-detail { display: flex; flex-direction: column; gap: 14px; overflow: auto; min-height: 0; }
.powder-members > summary { cursor: pointer; font-weight: 600; }
.powder-members .group-member { margin-top: 12px; }
.sewing-group-detail > * { flex-shrink: 0; }
.powder-total { box-sizing: border-box; max-width: 8em; width: 100%; padding: 6px 9px; border: 1px solid #b9c6d3; border-radius: 4px; }
.powder-dispatch { min-width: 1480px; }
.powder-dispatch .powder-spec { width: 216px; }
.powder-dispatch .powder-factory { width: 212px; }
.powder-dispatch .powder-quantity { width: 174px; }
.powder-dispatch .powder-source { width: 196px; }
.powder-dispatch .powder-total { max-width: none; text-overflow: ellipsis; }
.print-entry-table { width: 100%; min-width: 980px; }
.print-entry-table th:nth-last-child(2) { width: 140px; }
.print-entry-table th:last-child { width: 200px; }
.group-member { min-width: 0; }
.group-entry { border: 0; padding: 0; margin: 0; min-width: 0; }
.group-entry legend { font-weight: 600; padding: 8px 0; }
@media (min-width: 901px) {
  .plan-fields.sewing-receipt-fields { grid-template-columns: minmax(320px, 1.5fr) repeat(3, minmax(0, 1fr)); }
}
.entry-color-controls { display: flex; align-items: center; min-width: 0; }
.entry-color-controls > :first-child { min-width: 0; flex: 1; }
.entry-set-count { flex: 0 0 108px; margin-left: 8px; }
.product-choice { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.product-choice > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.product-choice small { flex: none; color: var(--erp-color-text-secondary); font-weight: normal; }
</style>
