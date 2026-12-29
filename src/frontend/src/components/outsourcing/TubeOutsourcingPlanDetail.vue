<script setup lang="ts">
import { focusTableInputBelow } from '@/utils/tableInputFocus'
import { computed, defineComponent, nextTick, onBeforeUnmount, onMounted, provide, ref, watch, watchEffect } from 'vue'
import { isAxiosError, isCancel } from 'axios'
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage'
import { ElMessage } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import MergedCell from '@/components/common/MergedCell.vue'
import { textSpans } from '@/utils/mergedCells'
import TubeOutsourcingDetailTable from './TubeOutsourcingDetailTable.vue'
import TubeOutsourcingPlanRecords from './TubeOutsourcingPlanRecords.vue'
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue'
import ReceiptQuantityInput from '@/components/inventory/ReceiptQuantityInput.vue'
import { activeReceiptTip, receiptSetFields } from '@/composables/useReceiptSets'
import ComponentSourceMaterials from './ComponentSourceMaterials.vue'
import OutsourcingFactoryOptionLabel from './OutsourcingFactoryOptionLabel.vue'
import { correctTubePlanRecord, dispatchTubePlan, fetchTubeOrder, fetchTubeSource, findTubePlanRecordCorrection, receiveTubePlan, updateTubePlanQuantity } from '@/api/tubeOutsourcing'
import { fetchTubeReceiptPreview } from '@/api/tubeReceipts'
import type { TubeDetailLine, TubeOrderDetail, TubePieceSource, TubePlanDispatchBatch, TubePlanPendingAction, TubePlanRecordCorrectionDraft, TubeSourceContext, TubeSourceKind, TubeSourceRow } from '@/types/tubeOutsourcing'
import type { TubeReceiptPreview } from '@/types/tubeReceipts'
import { sewingMemberLabel, defaultOutsourcingReceiptWarehouse, isCuttingSource, isDirectSource, noPrintingPiecesToReceive, tubeMaterialColumn, tubeOrderStatusLabel, tubeQuantityError, wholeTubeQuantity } from '@/utils/tubeOutsourcing'
import { sumOutsourcingAmounts, formatOutsourcingMoney, outsourcingLineAmount, outsourcingPriceError } from '@/utils/outsourcingPrices'
import FabricPlanColors from './FabricPlanColors.vue'
import SewingProductSelect from './SewingProductSelect.vue'
import type { ColorCount } from '@/utils/fabricPlanGroups'
import { fabricPlanOverview, sewingDisplayInputs } from '@/utils/fabricPlanOverview'
import { powderDetailAttribute } from '@/utils/powderGroups'
import { createClientUuid } from '@/utils/clientUuid'
import { componentSourceColumns, materialSpecificationValue, plannedMaterialSpecification } from '@/utils/componentSourceColumns'
import '@/styles/tubeOutsourcingDetail.scss'

const props = withDefaults(defineProps<{ order: TubeOrderDetail; warehouse: boolean; statusLabel?: string; entryAction?: string; blocked?: boolean; actionOnly?: boolean; readOnly?: boolean; groupMember?: boolean; groupEntry?: boolean; printEntryLabel?: string; entryHidden?: boolean; printMembers?: TubeOrderDetail[]; workshopMembers?: TubeOrderDetail[]; groupWarehouse?: string }>(), { actionOnly: false })
const emit = defineEmits<{ updated: [order: TubeOrderDetail]; refresh: []; cancel: []; closed: []; warehouses: [rows: TubeReceiptPreview['warehouses'], preferred: string] }>()
const EmbeddedEntry = defineComponent({ inheritAttrs: false, setup: (_, { slots }) => () => slots.default?.() })
const mode = ref<'' | 'DISPATCH' | 'RECEIPT'>('')
const loading = ref(false), saving = ref(false), message = ref(''), storageError = ref(false)
const checkingPending = ref(false)
const pending = ref<TubePlanPendingAction | null>(null)
const records = ref<InstanceType<typeof TubeOutsourcingPlanRecords> | null>(null)
const correctionActive = ref(false), correctionRefreshRequired = ref(false)
const correctionOrder = ref<TubeOrderDetail | null>(null)
const quantityEditing = ref(false), quantityRefreshRequired = ref(false), quantityError = ref('')
const quantityOrder = ref<TubeOrderDetail | null>(null), quantityValues = ref<Record<string, string>>({})
const priceValues = ref<Record<string, string>>({})
const source = ref<TubeSourceKind>(props.order.source_kind)
const sourceFactory = ref('')
const zone = ref(props.order.zone_id || ''), warehouseId = ref(''), remark = ref('')
const date = ref('')
const context = ref<TubeSourceContext | null>(null)
const receiptPreview = ref<TubeReceiptPreview | null>(null)
const entryTable = ref<HTMLTableElement | HTMLTableSectionElement | null>(null)
const printedTable = ref<HTMLTableElement | null>(null)
const materialTable = ref<HTMLTableElement | null>(null)
const quantityFocusRequested = ref(false)
const quantityIssueRow = ref('')
if (!props.groupEntry) provide(activeReceiptTip, ref(''))
interface EntryRow {
  id: string; component: string; name: string; fieldLabel?: string; quantity: string; factory: string; zone: string; sourceKey: string
  manualSource?: boolean
  printedStock: Record<string, string>; printedProcessor?: string
}
interface DispatchSource { key: string; kind: TubeSourceKind; zoneId: string | null; label: string }
const entries = ref<EntryRow[]>([])
const sourceContexts = ref(new Map<string, TubeSourceContext>())
const materialEntries = ref<Array<{ id: string; name: string; quantity: string; factory: string; zone: string; externalSupply: boolean }>>([])
const ownedOrderId = props.order.id
const ownedWarehouse = props.warehouse
let requestSequence = 0, disposed = false
const owned = useIdentityOwnedStorage({ storage: 'local', key: uid => `tube-outsourcing-plan-action:v1:${uid}:${ownedOrderId}`, legacyKeys: [`tube-outsourcing-plan-action:v1:unknown:${ownedOrderId}`] })
const isCurrent = () => !disposed && owned.isCurrent() && props.order.id === ownedOrderId && props.warehouse === ownedWarehouse
const identityBlocked = computed(() => !isCurrent())
const storageReason = ref('本地请求记录无法安全读取或清理，已暂停新操作，请先核对原请求结果。')
let pendingRaw: string | null = null
function storageAvailable(): boolean {
  if (!owned.isCurrent() || props.order.id !== ownedOrderId) return false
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
const cutting = computed(() => isCuttingSource(props.order.source_kind))
const partFlow = computed(() => props.order.part_flow === true)
const printPieces = computed(() => props.order.screen_print_pieces === true)
const inputMode = computed(() => mode.value === 'DISPATCH' && props.order.sewing_inputs === true)
const sewingFieldIssue = computed(() => inputMode.value && Boolean(quantityIssueRow.value))
const showPieceDispatchDemand = computed(() => mode.value === 'DISPATCH' && (props.order.sewing_inputs || printPieces.value))
const showReceiptDemand = computed(() => mode.value === 'RECEIPT' && (props.order.sewing_inputs === true || props.order.craft_name === '车缝'))
const sewingReceipt = computed(() => showReceiptDemand.value && !printPieces.value)
const rowReceiptZone = computed(() => mode.value === 'RECEIPT' && !sewingReceipt.value)
const sewingZone = ref('')
const options = computed(() => props.order.plan_options)
const perLineSources = computed(() => mode.value === 'DISPATCH' && options.value?.per_line_sources === true)
const splitPrinted = computed(() => inputMode.value && (context.value?.sewing_print_sources === true
  || (perLineSources.value && source.value === 'PROCESSOR' && context.value?.inputs?.some(piece => piece.screen_print_required))))
const printedSources = computed(() => new Map((context.value?.inputs ?? [])
  .filter(piece => piece.screen_print_required).map(piece => [piece.component_identity, piece] as const)))
const printedRows = computed(() => splitPrinted.value ? entries.value.flatMap(row => {
  const piece = printedSources.value.get(row.component)
  if (!piece) return []
  const warehouses = (piece.stock_zones || []).filter(stock => zoneName(stock.zone_id))
  for (const [zoneId, quantity] of Object.entries(row.printedStock)) {
    if (quantity.trim() && !warehouses.some(stock => stock.zone_id === zoneId)) {
      warehouses.push({ zone_id: zoneId, available_quantity: '0' })
    }
  }
  return [{ row, warehouses: warehouses.length ? warehouses : [{ zone_id: '', available_quantity: '0' }], processor: piece.processor_source }]
}) : [])
const processorDispatch = computed(() => inputMode.value && !perLineSources.value && source.value === 'PROCESSOR')
const processorSources = computed(() => new Map(context.value?.inputs
  ?.filter(piece => piece.processor_source && Number(piece.processor_source.available_quantity) > 0)
  .map(piece => [piece.component_identity, piece.processor_source!] as const)))
const processorFactories = computed(() => [...new Map([...processorSources.value.values()]
  .map(item => [item.factory_id, item.factory_name])).entries()])
const entryRows = computed(() => processorDispatch.value
  ? entries.value.filter(row => processorSources.value.get(row.component)?.factory_id === sourceFactory.value)
  : splitPrinted.value ? entries.value.filter(row => !printedSources.value.has(row.component)) : entries.value)
const hasDispatchQuantity = computed(() => mode.value === 'DISPATCH' && (
  entryRows.value.some(row => Number(row.quantity) > 0)
  || printedRows.value.some(({ row }) => Number(row.printedProcessor) > 0 || Object.values(row.printedStock).some(quantity => Number(quantity) > 0))
))
const hasEntryQuantity = computed(() => mode.value === 'RECEIPT'
  ? entryRows.value.some(row => Number(row.quantity) > 0) : hasDispatchQuantity.value)
const unit = computed(() => partFlow.value ? props.order.output_unit || '各行单位' : cutting.value ? '套' : '支')
const overview = computed(() => props.workshopMembers ? fabricPlanOverview(props.workshopMembers) : undefined)
type InternalPart = NonNullable<TubeOrderDetail['internal_sewing_parts']>[number] & { colors?: ColorCount[] }
const internalParts = computed<InternalPart[] | undefined>(() => overview.value?.internal ?? props.order.internal_sewing_parts)
type DisplayPiece = ReturnType<typeof sewingDisplayInputs>[number] & { colors?: ColorCount[] }
const inputParts = computed<DisplayPiece[]>(() => overview.value?.inputs
  ?? (props.warehouse ? props.order.inputs || [] : sewingDisplayInputs(props.order)))
const editableMembers = computed(() => props.workshopMembers?.filter(m => m.permissions.can_edit_quantity))
const mayEdit = computed(() => editableMembers.value ? editableMembers.value.length > 0 : props.order.permissions.can_edit_quantity === true)
const editProduct = ref(ownedOrderId)
const summary = computed(() => props.order.plan_summary)
const locked = computed(() => !isCurrent() || props.order.id !== ownedOrderId || props.blocked || loading.value || checkingPending.value || saving.value || Boolean(pending.value) || storageError.value || correctionActive.value || quantityEditing.value)
const canEditQuantity = computed(() => !printPieces.value && !props.readOnly && !props.warehouse && mayEdit.value && !locked.value && !mode.value)
const quantityLocked = computed(() => !isCurrent() || props.warehouse || props.blocked || loading.value || saving.value || checkingPending.value || Boolean(pending.value) || storageError.value || quantityRefreshRequired.value || quantityOrder.value?.permissions.can_edit_quantity !== true)
const direct = computed(() => isDirectSource(source.value))
const dispatchSources = computed(() => (options.value?.source_kinds || [])
  .filter(item => item.value !== 'RAW_PIPE' && (!splitPrinted.value || item.value !== 'PROCESSOR')))
const tubeDispatch = computed(() => mode.value === 'DISPATCH' && !cutting.value)
const warehouseDispatch = computed(() => tubeDispatch.value && !perLineSources.value && !direct.value)
const dispatchSourceLabels: Partial<Record<TubeSourceKind, string>> = {
  METAL: '金工车间直发',
  PUBLIC_SEMI: '从仓库发（已入库、未喷塑）',
  RAW_PIPE: '从仓库发（原材料）',
  SEWING: '车缝车间直发',
}
const sourceZones = computed(() => zonesForSource(source.value))
const rowSources = computed(() => dispatchSources.value.flatMap<DispatchSource>(({ value: kind, label }) => {
  if (kind === 'PROCESSOR') return []
  if (isDirectSource(kind)) return [{ key: kind, kind, zoneId: null, label: dispatchSourceLabels[kind] || label }]
  return zonesForSource(kind).map(item => ({
    key: dispatchSourceKey(kind, item.id), kind, zoneId: item.id,
    label: zoneName(item.id),
  }))
}))
const rowSourceByKey = computed(() => new Map(rowSources.value.map(item => [item.key, item])))
const printingStockZones = computed(() => new Map(
  mode.value === 'DISPATCH' && !perLineSources.value && printPieces.value && source.value === 'CUTTING'
    ? (context.value?.rows ?? []).map(row => [row.component_identity,
      row.stock_zones?.filter(stock => zonesForSource('PUBLIC_PIECE').some(item => item.id === stock.zone_id)) ?? []] as const)
    : [],
))
const receiptZones = computed(() => (receiptPreview.value?.zones || []).filter(item => item.warehouse_id === warehouseId.value))
const canDispatch = computed(() => props.warehouse && props.order.permissions.can_dispatch && !locked.value)
const canReceive = computed(() => props.warehouse && props.order.permissions.can_receive === true
  && !noPrintingPiecesToReceive(props.order) && !locked.value)
const requestedMode = computed(() => props.entryAction === 'return' ? 'RECEIPT' : 'DISPATCH')
const dialogMode = computed(() => mode.value || pending.value?.kind || requestedMode.value)
const actionUnavailable = computed(() => {
  if (identityBlocked.value) return '身份尚未核验或已变化，请核验身份后重新打开。'
  if (storageError.value) return storageReason.value
  if (props.blocked) return '正在核对委外总单，请稍后重新加载。'
  if (checkingPending.value) return '正在核对上次提交结果，请稍候。'
  if (!props.warehouse || !(requestedMode.value === 'DISPATCH' ? props.order.permissions.can_dispatch : props.order.permissions.can_receive)) return '当前没有此委外总单的办理权限，请刷新核对。'
  if (requestedMode.value === 'RECEIPT' && noPrintingPiecesToReceive(props.order)) return '丝印厂当前没有待交裁片。'
  return pending.value ? '请先核对上次提交结果，再办理新的收发。' : '请重新加载后办理本次收发。'
})
const printMemberNames = computed(() => new Map(props.order.sewing_products?.map(product => [product.id, sewingMemberLabel(product)])))
const workshopColors = computed(() => [...new Set(props.workshopMembers?.map(m =>
  m.sewing_products?.find(p => p.id === m.id)?.product_color_display || m.color || '颜色未填'))].join('、'))
const workshopStatuses = computed(() => [...new Set(props.workshopMembers?.map(m => tubeOrderStatusLabel(m.status, true, m.screen_print_pieces)))].join('、'))
const workshopPlannedAmount = computed(() => {
  const members = props.workshopMembers || [props.order]
  const amounts = members.map(m => m.plan_summary?.planned_amount === undefined ? m.planned_amount : m.plan_summary.planned_amount)
  const amount = sumOutsourcingAmounts(amounts.map(value => value ?? null))
  return amount === null ? (members.some((m, i) => m.fees_deferred && amounts[i] === null) ? '暂缓' : '未录入')
    : formatOutsourcingMoney(amount) + ' 元'
})
const overviewReceiptAmount = computed(() => props.workshopMembers
  ? sumOutsourcingAmounts(props.workshopMembers.map(m => m.plan_summary?.received_amount ?? null))
  : summary.value?.received_amount)
const unknownReceiptAmount = computed(() => props.workshopMembers
  ? props.workshopMembers.some(m => m.plan_summary?.has_unknown_receipt_amount) : summary.value?.has_unknown_receipt_amount)
const detailLines = computed<(TubeDetailLine & { sources?: TubeDetailLine[]; productLabel?: string; colors?: ColorCount[] })[]>(() => props.printMembers
  ? props.printMembers.flatMap(member => member.lines.map(line => ({ ...line,
    productLabel: printMemberNames.value.get(member.id), expected_return_date: line.expected_return_date || member.expected_return_date,
  })))
  : overview.value?.lines ?? props.order.lines)
const showExternalParts = computed(() => !props.order.sewing_inputs || detailLines.value.length > 0)
const columns = computed(() => partFlow.value ? [
  ...(props.printMembers || (props.workshopMembers && printPieces.value) ? [{ key: 'productLabel', label: '产品及颜色', width: 200 }] : []),
  { key: 'part_name', label: printPieces.value ? '裁片' : '部位', width: 160 }, { key: 'specification', label: '规格', width: 160 }, { key: 'unit', label: '单位', width: 70 },
  ...componentSourceColumns,
  { key: 'factory_name', label: '计划加工厂', width: 160 },
  { key: 'expected_return_date', label: '预计回货日期', width: 125 },
  { key: 'bom_quantity', label: 'BOM需求', width: 120, num: true },
  { key: 'quantity', label: '目标数量', width: 120, num: true },
  ...(!props.order.sewing_inputs ? [{ key: 'dispatched_quantity', label: '累计实发', width: 120, num: true }] : []),
  { key: 'received_quantity', label: printPieces.value ? '累计回仓' : '累计入库', width: 120, num: true },
  ...(printPieces.value ? [
    { key: 'transferred_quantity', label: '直送车缝厂', width: 120, num: true },
    { key: 'receivable_quantity', label: '丝印厂待交', width: 120, num: true },
  ] : []),
  ...(!props.warehouse ? [
    { key: 'unit_price', label: printPieces.value ? '丝印单价' : '部位单价', width: 145, num: true },
    { key: 'planned_amount', label: '计划金额（元）', width: 130, num: true },
    { key: 'received_amount', label: '回货金额（元）', width: 150, num: true },
  ] : []),
] : [
  { key: 'part_name', label: '部位', width: 130 }, { key: cutting.value ? 'fabric_material' : 'material', label: '材质', width: 90 },
  ...(!cutting.value ? [{ key: 'shape', label: '形状', width: 80 }] : []),
  { key: 'specification', label: '规格', width: 150 },
  ...(cutting.value ? [{ key: 'fabric_color', label: '颜色', width: 90 }, { key: 'pieces_per_set', label: '每套片数', width: 90, num: true }] : []),
  ...(!cutting.value ? [{ key: 'thickness', label: '厚度 mm', width: 85 }, { key: 'spray_color', label: '喷塑颜色', width: 90 }] : []),
  { key: 'factory_name', label: '计划加工厂', width: 150 },
  { key: 'expected_return_date', label: '预计回货日期', width: 125 },
  { key: 'bom_quantity', label: `BOM数量（${unit.value}）`, width: 120, num: true },
  { key: 'purchase_reference', label: `采购入库参考（${unit.value}）`, width: 150, num: true },
  { key: 'quantity', label: `计划数量（${unit.value}）`, width: 120, num: true },
  { key: 'dispatched_quantity', label: '累计实发', width: 110, num: true },
  { key: 'received_quantity', label: '累计入库', width: 110, num: true },
  ...(!props.warehouse ? [
    ...(!cutting.value ? [
      { key: 'unit_area_sqm', label: '单支面积（㎡）', width: 120, num: true },
      { key: 'line_area_sqm', label: '计划面积（㎡）', width: 120, num: true },
      { key: 'price_unit', label: '计价方式', width: 95 },
    ] : []),
    { key: 'unit_price', label: cutting.value ? `计划单价（元/${unit.value}）` : '计划单价', width: 145, num: true },
    { key: 'planned_amount', label: '计划金额（元）', width: 130, num: true },
  ] : []),
])
const quantityColumns = computed(() => partFlow.value ? [
  { key: 'part_name', label: '部位', width: 180 }, { key: 'specification', label: '规格', width: 160 },
  ...componentSourceColumns, { key: 'unit', label: '单位', width: 80 },
  { key: 'quantity', label: '目标数量', width: 150, num: true },
  { key: 'unit_price', label: '部位单价', width: 170, num: true },
] : [
  ...columns.value.filter(column => ['part_name', 'material', 'fabric_material', 'shape', 'specification', 'fabric_color', 'pieces_per_set', 'thickness', 'spray_color'].includes(column.key)),
  ...(!cutting.value ? [{ key: 'cutting_length_mm', label: '切割长度 mm', width: 100 }] : []),
  { key: 'purchase_reference', label: `采购入库参考（${unit.value}）`, width: 150, num: true },
  { key: 'dispatched_quantity', label: `累计已发（${unit.value}）`, width: 140, num: true },
  { key: 'quantity', label: `计划数量（${unit.value}）`, width: 150, num: true },
])
const number = (value: unknown) => value == null || value === '' || !Number.isFinite(Number(value)) ? '—' : Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 4 })
const progress = computed(() => Math.min(100, Math.max(0, Number(summary.value?.receipt_progress) || 0)))
const printProgress = computed(() => {
  // 服务端按每行 BOM 封顶后已算入直送。合单按各色需求量加权，不能再加一次直送。
  const plans = props.printMembers || props.workshopMembers || [props.order]
  let demand = 0, covered = 0
  const units = new Set<string>()
  for (const {plan_summary: plan} of plans) {
    if (plan?.receipt_progress == null || !Number.isFinite(Number(plan.receipt_progress))) return '—'
    for (const item of plan.quantity_totals || []) units.add(item.unit)
    demand += Number(plan.bom_quantity)
    covered += Number(plan.bom_quantity) * Number(plan.receipt_progress)
  }
  return demand > 0 && units.size <= 1 ? number(covered / demand) + '%' : '—'
})
function errorText(cause: unknown, fallback: string) {
  if (isAxiosError(cause)) return cause.response?.data?.error?.message || cause.response?.data?.detail || fallback
  return cause instanceof Error ? cause.message : fallback
}
function today() { const now = new Date(); return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}` }
function receiptDemand(id: string) {
  const line = props.order.lines.find(item => item.id === id)
  return line?.bom_quantity ?? line?.order_required
}
function received(id: string) { return props.order.lines.find(line => line.id === id)?.received_quantity ?? '0' }
function sent(id: string) { return (inputMode.value ? props.order.inputs?.find(line => line.component_identity === id)?.dispatched_quantity : props.order.lines.find(line => line.id === id)?.dispatched_quantity) ?? '0' }
function planned(id: string) { return inputMode.value ? props.order.inputs?.find(line => line.component_identity === id)?.target_quantity : props.order.lines.find(line => line.id === id)?.quantity }
function entryUnit(id: string) { return (inputMode.value ? props.order.inputs?.find(line => line.component_identity === id)?.unit : props.order.lines.find(line => line.id === id)?.unit) || unit.value }
function dispatchAmount(value: unknown, rowUnit: string) {
  const amount = number(value)
  return inputMode.value && amount !== '—' && rowUnit ? `${amount} ${rowUnit}` : amount
}
function totalText(field: 'bom_quantity' | 'planned_quantity' | 'dispatched_quantity' | 'received_quantity' | 'transferred_quantity' | 'receivable_quantity', member = props.order) {
  const members = props.workshopMembers || [member]
  if (field === 'dispatched_quantity' && members.every(plan => plan.plan_summary?.dispatch_required === false)) return '无需外发'
  const byUnit = new Map<string, number>()
  const add = (unit: string, value: unknown) => byUnit.set(unit, (byUnit.get(unit) || 0) + Number(value || 0))
  for (const plan of members) {
    if (field === 'bom_quantity' && plan.plan_summary?.bom_quantities) {
      for (const row of plan.plan_summary.bom_quantities) add(row.unit, row.quantity)
    } else if (field === 'dispatched_quantity' && plan.sewing_inputs) {
      for (const row of plan.plan_summary?.input_totals || []) add(row.unit, row.dispatched_quantity)
    } else {
      for (const row of plan.plan_summary?.quantity_totals || []) add(row.unit, row[field])
      if (field === 'bom_quantity' || field === 'planned_quantity') {
        for (const part of plan.internal_sewing_parts || []) add(part.unit, part.quantity)
      }
    }
  }
  return [...byUnit].map(([unit, n]) => `${number(n)} ${unit}`).join(' / ') || '—'
}
function dispatchRemaining(id: string) { return Math.max(Number(planned(id)) - Number(sent(id)), 0) }
function quantityReferenceKnown(line: TubeDetailLine) {
  const reference = line.purchase_reference
  return reference?.quantity != null && reference.unit === unit.value && Number.isFinite(Number(reference.quantity)) && Number(reference.quantity) >= 0
}
async function openQuantityEditor() {
  if (!canEditQuantity.value || !storageAvailable()) return
  editProduct.value = editableMembers.value?.[0]?.id || ownedOrderId
  quantityEditing.value = true; quantityOrder.value = null; quantityValues.value = {}; quantityError.value = ''; quantityRefreshRequired.value = false
  priceValues.value = {}
  await loadQuantityEditor()
}
function closeQuantityEditor() {
  if (saving.value) return
  requestSequence += 1; quantityEditing.value = false; loading.value = false
  quantityOrder.value = null; quantityValues.value = {}; quantityError.value = ''; quantityRefreshRequired.value = false
  priceValues.value = {}
}
async function loadQuantityEditor() {
  if (!quantityEditing.value || !isCurrent() || props.warehouse || props.blocked || loading.value || saving.value || checkingPending.value || pending.value || storageError.value) return
  const sequence = ++requestSequence
  const current = () => isCurrent() && quantityEditing.value && sequence === requestSequence
  loading.value = true; quantityError.value = ''; quantityRefreshRequired.value = true
  try {
    owned.assertCurrent()
    const latest = await fetchTubeOrder(editProduct.value, false)
    if (!current()) return
    if (latest.id !== editProduct.value || !latest.is_plan || !latest.etag) throw new Error('总单核对结果不完整，请重新加载。')
    const previous = quantityValues.value
    quantityValues.value = Object.fromEntries(latest.lines.map(line => [line.id, previous[line.id] ?? line.quantity]))
    priceValues.value = Object.fromEntries(latest.lines.map(line => [line.id, priceValues.value[line.id] ?? line.unit_price ?? '']))
    quantityOrder.value = latest; quantityRefreshRequired.value = false
    if (latest.permissions.can_edit_quantity !== true) quantityError.value = '当前没有修改计划数量的权限，请关闭后刷新核对。'
    emit('updated', latest)
  } catch (cause) {
    if (current()) quantityError.value = errorText(cause, '计划数量读取失败，请重新加载。')
  } finally { if (current()) loading.value = false }
}
async function saveQuantity() {
  if (!quantityEditing.value || quantityLocked.value || !quantityOrder.value) return
  quantityError.value = ''
  const original = quantityOrder.value
  const lines = original.lines.map(line => ({ order_line_id: line.id, quantity: (quantityValues.value[line.id] ?? '').trim(),
    ...(partFlow.value && priceValues.value[line.id]?.trim() ? { unit_price: priceValues.value[line.id]!.trim() } : {}) }))
  if (!lines.length || lines.some(line => wholeTubeQuantity(line.quantity) === null || Number(line.quantity) <= 0)) { quantityError.value = '每个部件的计划数量须为正整数。'; return }
  let changed = false
  for (const line of original.lines) {
    if (partFlow.value) {
      const price = priceValues.value[line.id]?.trim() || ''
      if ((price || line.unit_price != null) && outsourcingPriceError(price)) { quantityError.value = `${line.part_name}：${outsourcingPriceError(price)}`; return }
      if (price && (line.unit_price == null || outsourcingLineAmount('1', price) !== outsourcingLineAmount('1', line.unit_price))) changed = true
    }
    const quantity = Number(quantityValues.value[line.id])
    if (quantity === Number(line.quantity)) continue
    changed = true
    if (quantity < Number(line.dispatched_quantity ?? '0')) { quantityError.value = `${line.part_name}：计划数量不能小于累计已发 ${number(line.dispatched_quantity ?? '0')} ${unit.value}。`; return }
  }
  if (!changed) { closeQuantityEditor(); return }
  const sequence = ++requestSequence
  const current = () => isCurrent() && quantityEditing.value && sequence === requestSequence
  saving.value = true
  try {
    owned.assertCurrent()
    const result = await updateTubePlanQuantity(original.id, { lines }, original.etag)
    if (!current()) return
    if (result.id !== original.id || !result.is_plan || !result.etag) throw new Error('保存结果尚未确认。')
    saving.value = false; closeQuantityEditor(); emit('updated', result)
    if (isCurrent()) ElMessage.success('计划数量已更新。')
  } catch (cause) {
    if (!current()) return
    quantityRefreshRequired.value = !isAxiosError(cause) || cause.response?.status !== 400
    quantityError.value = errorText(cause, '保存结果尚未确认。') + (quantityRefreshRequired.value ? ' 请重新加载最新总单，核对填写数量后再保存。' : '')
  } finally { if (current()) saving.value = false }
}
function dispatchSourceKey(kind: TubeSourceKind, zoneId: string | null) {
  return zoneId ? `${kind}:${zoneId}` : kind
}
function zonesForSource(kind: TubeSourceKind) {
  const choices = options.value?.zones || []
  if (kind === 'PUBLIC_SEMI' && perLineSources.value) {
    return choices.filter(item => item.warehouse_name === '原料管材仓' && item.warehouse_type === 'MATERIAL')
  }
  const zones = choices.filter(item => item.warehouse_type === (kind === 'RAW_PIPE' ? 'MATERIAL' : 'SEMI_FINISHED'))
  if (kind === 'PUBLIC_PIECE' && (perLineSources.value || printPieces.value)) {
    return zones.filter(item => item.warehouse_name === '裁剪布面仓' && (!printPieces.value || item.name === '三楼'))
  }
  return zones
}
function entryContext(row: EntryRow) {
  return perLineSources.value ? sourceContexts.value.get(row.sourceKey) : context.value
}
function dispatchBasis(basis: TubeSourceContext | null | undefined, component: string) {
  return (inputMode.value ? basis?.inputs : basis?.rows)?.find(item => item.component_identity === component)
}
function entryMaterial(row: EntryRow): Partial<Pick<TubeSourceRow, 'component_source_materials' | 'component_material_selection_snapshot' | 'input_material_selection_snapshot' | 'output_material_selection_snapshot' | 'material' | 'fabric_material' | 'fabric_color' | 'pieces_per_set' | 'specification' | 'cutting_length_mm' | 'thickness' | 'spray_color'>> {
  if (mode.value === 'DISPATCH') {
    const material = dispatchBasis(entryContext(row) || context.value, row.component)
    if (material) return material
  }
  return (inputMode.value ? props.order.inputs?.find(item => item.component_identity === row.component)
    : props.order.lines.find(item => item.id === row.id)) || {}
}
function entryAttribute(row: EntryRow, key: 'material' | 'specification' | 'cutting_length_mm' | 'fabric_color') {
  const material = entryMaterial(row)
  return (key === 'material' && cutting.value ? material.fabric_material || material.material : material[key]) || '—'
}
function entryFactory(id: string) { return (inputMode.value ? props.order.inputs?.find(line => line.component_identity === id)?.factory_name : props.order.lines.find(line => line.id === id)?.factory_name) || '—' }
function printParent(row: EntryRow) {
  return props.order.lines.find(line => line.id === row.id)?.parent_name || '—'
}
/** 上下几行写的一样就合成一格；数量、来源和库区还是一行一格 */
const spansOf = <Row extends { id: string }>(rows: Row[], columns: Parameters<typeof textSpans<Row>>[1]) => {
  const spans = textSpans(rows, columns)
  return new Map(rows.map((row, index) => [row.id, spans[index]!]))
}
const specificationText = (row: EntryRow) => entryAttribute(row, 'specification')
const factoryText = (row: EntryRow) => entryFactory(row.id)
const printSpans = computed(() => spansOf(entryRows.value, [
  ['product', () => props.printEntryLabel || ''], ['parent', printParent], null, ['specification', specificationText], ['factory', factoryText],
]))
const partSpans = computed(() => spansOf(entryRows.value, [
  printPieces.value ? ['parent', printParent] : null, null, ['specification', specificationText],
  ...componentSourceColumns.map(column => [column.key,
    (row: EntryRow) => (entryMaterial(row).component_source_materials || []).map(source => source[column.sourceField] || '未记录').join('\n')] as const),
  null, ['factory', factoryText],
]))
const entrySpans = computed(() => spansOf(entries.value, [
  null, ['material', row => entryAttribute(row, 'material')], cutting.value ? ['specification', specificationText] : null,
  ...(cutting.value ? [['color', (row: EntryRow) => entryAttribute(row, 'fabric_color')] as const]
    : [['shape', (row: EntryRow) => tubeMaterialColumn(entryMaterial(row), 'shape')] as const, null,
      ['color', (row: EntryRow) => tubeMaterialColumn(entryMaterial(row), 'spray_color')] as const]),
  null, ['factory', factoryText],
]))
const materialSpans = computed(() => spansOf(materialEntries.value, [
  null, ['specification', row => materialSpecificationValue(materialSource(row.id) || {})],
  ['material', row => materialSource(row.id)?.material || ''], ['color', row => materialSource(row.id)?.color || ''],
]))
function printedPiece(component: string) {
  return inputMode.value ? printedSources.value.get(component) : undefined
}
function processorRemaining(id: string) {
  return Number(props.order.lines.find(line => line.id === id)?.receivable_quantity ?? 0)
}
function entryAvailable(row: EntryRow) {
  const remaining = dispatchRemaining(row.id)
  if (perLineSources.value) {
    const basis = dispatchBasis(entryContext(row), row.component)
    return basis ? Math.min(remaining, Number(basis.max_quantity)) : null
  }
  if (processorDispatch.value) return Math.min(remaining, Number(processorSources.value.get(row.component)?.available_quantity) || 0)
  if (printPieces.value) return Math.min(remaining, Number(dispatchStockQuantity(row) || 0))
  const piece = printedPiece(row.component)
  return piece ? Math.min(remaining, Number(piece.max_quantity)) : remaining
}
async function useCutPieceStock(row: EntryRow, zoneId: string) {
  if (locked.value || !options.value?.source_kinds.some(item => item.value === 'PUBLIC_PIECE')) return
  if (perLineSources.value) {
    await changeRowSource(row, dispatchSourceKey('PUBLIC_PIECE', zoneId))
    return
  }
  source.value = 'PUBLIC_PIECE'
  zone.value = zoneId
  await loadSource()
}
function zoneName(id: string) {
  const item = options.value?.zones.find(zone => zone.id === id)
  return item ? `${item.warehouse_name} / ${item.name}` : ''
}
function dispatchStockQuantity(row: EntryRow) {
  const current = entryContext(row)
  // 管材和旧裁片直发的数量上限用于校验，只有库存来源才有库区可用量。
  if (!partFlow.value && isDirectSource(current?.source_kind)) return null
  const basis = dispatchBasis(current, row.component)
  return basis && !basis.blockers.length ? basis.max_quantity : null
}
const metalLimits = computed(() => {
  const limits = new Map<string, { capacity: number; reason: string; hint: string }>()
  if (!tubeDispatch.value || loading.value) return limits
  for (const row of entries.value) {
    if ((perLineSources.value ? row.sourceKey : source.value) !== 'METAL') continue
    const current = entryContext(row)
    const basis = dispatchBasis(current, row.component)
    const remaining = dispatchRemaining(row.id)
    const blocker = [...(current?.blockers || []), ...(basis?.blockers || [])].join('；')
    const capacity = current?.ready && basis && !blocker ? Math.min(remaining, Number(basis.max_quantity)) : 0
    const reason = !remaining ? '本单已发完' : blocker || (!current ? message.value : '') || '当前暂无可直发数量'
    const hint = capacity < remaining ? capacity ? `金工可直发 ${number(capacity)} 支` : reason : ''
    limits.set(row.id, { capacity, reason: capacity ? '' : reason, hint })
  }
  return limits
})
function materialSource(id: string) { return context.value?.material_rows?.find(row => row.bom_line_id === id) }
const materialFactoryChoices = computed(() => {
  const factories = context.value?.factories || []
  if (!inputMode.value) return factories
  const byId = new Map(factories.map(factory => [factory.id, factory]))
  const planIds = new Set(props.order.lines.map(line => line.factory_id))
  return Array.from(planIds, id => byId.get(id)).filter(factory => factory !== undefined)
})
function materialFactory(id: string) {
  const planned = (props.order.planned_materials || []).filter(row => row.bom_line_id === id)
  const ids = [...new Set(planned.map(row => row.factory_id).filter(Boolean))]
  return ids.length === 1 ? { id: ids[0]!, name: planned.find(row => row.factory_id === ids[0])?.factory_name || '—' } : null
}
function fetchDispatchSource(kind: TubeSourceKind, zoneId: string | null) {
  owned.assertCurrent()
  return fetchTubeSource({
    ...(props.order.schedule_product_id ? { schedule_product_id: props.order.schedule_product_id } : { product_line_id: props.order.product_line_id }),
    source_kind: kind, plan_id: props.order.id,
    ...(props.order.craft_id ? { craft_id: props.order.craft_id } : {}), ...(zoneId ? { zone_id: zoneId } : {}),
  })
}
async function loadRowSource(selection: DispatchSource, sequence: number) {
  const result = await fetchDispatchSource(selection.kind, selection.zoneId)
  if (isCurrent() && sequence === requestSequence) sourceContexts.value.set(selection.key, result)
}
// 只预读直发不足的普通裁片可能用到的库区。同一库区共用一次查询，填套数时不打断输入。
const pieceSources = computed(() => {
  if (!perLineSources.value || !showPieceDispatchDemand.value || !context.value?.ready) return []
  const stock = rowSources.value.filter(option => option.kind === 'PUBLIC_PIECE')
  const cutting = sourceContexts.value.get('CUTTING')
  return entryRows.value.flatMap(row => {
    if (row.manualSource || printedPiece(row.component) || !dispatchRemaining(row.id)) return []
    const basis = dispatchBasis(cutting, row.component)
    if (cutting && (!basis || basis.blockers.length)) return []
    const directLimit = Number(basis?.max_quantity || 0)
    const choices = !cutting ? stock : stock.filter(option => directLimit < dispatchRemaining(row.id)
      && basis?.stock_zones?.some(zone => zone.zone_id === option.zoneId && Number(zone.available_quantity) > directLimit))
    return [{ row, choices, directLimit, fallback: cutting ? 'CUTTING' : '' }]
  })
})
watchEffect(() => {
  if (locked.value) return
  for (const { row, choices, directLimit, fallback } of pieceSources.value) {
    const quantity = wholeTubeQuantity(row.quantity) || 1
    if (quantity <= directLimit || choices.some(option => !sourceContexts.value.has(option.key))) {
      row.sourceKey = fallback
      continue
    }
    const available = choices.filter(option => {
      const stock = sourceContexts.value.get(option.key)
      const basis = dispatchBasis(stock, row.component)
      return stock?.ready && basis && !basis.blockers.length && Number(basis.max_quantity) >= quantity
    })
    row.sourceKey = available.length === 1 ? available[0]!.key : available.length ? '' : fallback
  }
})
async function changeRowSource(row: EntryRow, key = '') {
  if (locked.value || row.sourceKey === key) return
  row.manualSource = true
  row.sourceKey = key
  message.value = ''; quantityIssueRow.value = ''
  const selection = rowSourceByKey.value.get(key)
  if (!selection || sourceContexts.value.has(key)) return
  const sequence = requestSequence
  loading.value = true
  try {
    await loadRowSource(selection, sequence)
  } catch (cause) {
    if (!isCancel(cause) && isCurrent() && sequence === requestSequence) {
      if (row.sourceKey === key) row.sourceKey = ''
      message.value = `${row.name}：${errorText(cause, '发料来源加载失败。')}`
    }
  } finally {
    if (isCurrent() && sequence === requestSequence) loading.value = false
  }
}
async function loadSource() {
  if (!isCurrent()) return
  const sequence = ++requestSequence
  context.value = null; message.value = ''; quantityIssueRow.value = ''
  sourceContexts.value.clear()
  if (!direct.value && !zone.value) return
  loading.value = true
  try {
    const zoneId = direct.value ? null : zone.value
    const result = await fetchDispatchSource(source.value, zoneId)
    if (!isCurrent() || disposed || sequence !== requestSequence) return
    context.value = result
    if (processorDispatch.value && !processorFactories.value.some(([id]) => id === sourceFactory.value)) {
      sourceFactory.value = processorFactories.value.length === 1 ? processorFactories.value[0]![0] : ''
    }
    const previousMaterials = new Map(materialEntries.value.map(row => [row.id, row]))
    materialEntries.value = cutting.value && !processorDispatch.value ? (result.material_rows || []).map(row => {
      if (row.external_supply) return { id: row.bom_line_id, name: row.name, externalSupply: true, quantity: '', factory: '', zone: '' }
      const previous = previousMaterials.get(row.bom_line_id)
      const selected = materialFactoryChoices.value.find(factory => factory.id === previous?.factory) ?? materialFactoryChoices.value[0]
      return {
        ...(previous || { id: row.bom_line_id, name: row.name, quantity: '', zone: row.zones.length === 1 ? row.zones[0]!.zone_id : '' }),
        externalSupply: false, factory: (inputMode.value ? selected?.id : materialFactory(row.bom_line_id)?.id) ?? '',
      }
    }) : []
    const unavailable = result.rows.filter(row => row.processing_not_enabled_reason)
      .map(row => `${row.part_name}：${row.processing_not_enabled_reason}`).join('；')
    if (!perLineSources.value && (unavailable || !result.ready)) {
      message.value = unavailable || result.blockers.join('；') || '当前来源不可发出，请核对后重试。'
    }
    if (perLineSources.value) {
      const key = dispatchSourceKey(source.value, zoneId)
      sourceContexts.value.set(key, result)
      const selected = new Set(entryRows.value.map(row => row.sourceKey))
      for (const { choices } of pieceSources.value) for (const option of choices) selected.add(option.key)
      await Promise.all(rowSources.value.filter(item => item.key !== key && selected.has(item.key))
        .map(item => loadRowSource(item, sequence)))
    }
  } catch (cause) { if (isCancel(cause)) return; if (isCurrent() && !disposed && sequence === requestSequence) message.value = errorText(cause, '实际发货来源加载失败。') }
  finally { if (isCurrent() && !disposed && sequence === requestSequence) loading.value = false }
}
async function changeSource(kind: TubeSourceKind) {
  if (locked.value || kind === source.value) return
  if (source.value === 'PROCESSOR' || kind === 'PROCESSOR') {
    entries.value.forEach(row => { row.quantity = '' })
    setCount.value = ''
    sourceFactory.value = ''
  }
  source.value = kind
  zone.value = direct.value || tubeDispatch.value ? '' : sourceZones.value[0]?.id || ''
  await loadSource()
}
function changeReceiptWarehouse(id: string) {
  warehouseId.value = id
  const isPrintDefault = printPieces.value && receiptPreview.value?.warehouses.some(item => item.id === id && item.name === '裁剪布面仓')
  const defaultZone = isPrintDefault ? receiptZones.value.find(item => item.name === '三楼')?.id ?? ''
    : receiptZones.value.length === 1 ? receiptZones.value[0]!.id : ''
  sewingZone.value = defaultZone
  entries.value.forEach(row => { row.zone = defaultZone })
}
async function open(kind: 'DISPATCH' | 'RECEIPT') {
  if (kind === 'DISPATCH' ? !canDispatch.value : !canReceive.value) return
  mode.value = kind; message.value = ''; quantityIssueRow.value = ''; date.value = today(); remark.value = ''; receiptPreview.value = null
  setCount.value = ''
  materialEntries.value = []
  entries.value = props.order.lines.map(line => ({ id: line.id, component: line.component_identity, name: line.part_name, quantity: '', factory: line.factory_id, zone: '', sourceKey: '', printedStock: {} }))
  if (kind === 'DISPATCH' && props.order.sewing_inputs) entries.value = (props.order.inputs || []).map(line => ({ id: line.component_identity, component: line.component_identity, name: line.part_name, fieldLabel: `${line.parent_name} / ${line.part_name}`, quantity: '', factory: line.factory_id, zone: '', sourceKey: '', printedStock: {} }))
  if (kind === 'DISPATCH') {
    sourceFactory.value = ''
    if (perLineSources.value) {
      const preferred = tubeDispatch.value ? 'METAL' : inputMode.value || printPieces.value ? 'CUTTING' : props.order.source_kind
      const initial = rowSourceByKey.value.get(preferred)
        ?? rowSources.value.find(item => !item.zoneId) ?? rowSources.value[0]
      if (!initial && !options.value?.source_kinds.some(item => item.value === 'PROCESSOR')) {
        message.value = '当前没有可选的发料来源。'
        return
      }
      source.value = initial?.kind ?? 'PROCESSOR'
      zone.value = initial?.zoneId ?? ''
      if (initial && !initial.zoneId) entries.value.forEach(row => { row.sourceKey = initial.key })
      await loadSource()
      return
    }
    const canUseMetal = options.value?.source_kinds.some(item => item.value === 'METAL')
    source.value = tubeDispatch.value && canUseMetal ? 'METAL' : props.order.source_kind
    zone.value = direct.value ? '' : props.order.zone_id || ''
    if (!direct.value && !sourceZones.value.some(item => item.id === zone.value)) {
      zone.value = tubeDispatch.value ? '' : sourceZones.value[0]?.id || ''
    }
    await loadSource()
  } else {
    const sequence = ++requestSequence
    loading.value = true
    try {
      owned.assertCurrent()
      const preview = await fetchTubeReceiptPreview(ownedOrderId, true)
      if (!isCurrent() || disposed || sequence !== requestSequence) return
      receiptPreview.value = preview
      if (preview.order.etag !== props.order.etag) emit('updated', preview.order)
      if (!isCurrent()) return
      if (noPrintingPiecesToReceive(preview.order)) {
        mode.value = ''
        message.value = '丝印厂当前没有待交裁片。'
        return
      }
      const defaultWarehouse = printPieces.value
        ? preview.warehouses.find(item => item.name === '裁剪布面仓')?.id
        : defaultOutsourcingReceiptWarehouse(preview.order.source_kind, preview.warehouses) ?? preview.warehouses[0]?.id
      if (props.groupEntry) emit('warehouses', preview.warehouses, defaultWarehouse ?? '')
      changeReceiptWarehouse(props.groupEntry ? props.groupWarehouse || defaultWarehouse || '' : defaultWarehouse ?? '')
      if (!preview.can_receive) message.value = preview.blockers.join('；') || '当前不能办理入库。'
    } catch (cause) { if (isCancel(cause)) return; if (isCurrent() && !disposed && sequence === requestSequence) message.value = errorText(cause, '入库选项读取失败。') }
    finally { if (isCurrent() && !disposed && sequence === requestSequence) loading.value = false }
  }
}
function close() { if (!saving.value) { mode.value = ''; requestSequence += 1; loading.value = false; emit('closed') } }
async function reloadAction() {
  if (saving.value || loading.value || checkingPending.value) return
  if (pending.value) { await postPending(); return }
  if (identityBlocked.value || storageError.value || props.blocked) { emit('refresh'); return }
  if (!mode.value) {
    if (requestedMode.value === 'DISPATCH' ? canDispatch.value : canReceive.value) await open(requestedMode.value)
    else emit('refresh')
    return
  }
  if (mode.value === 'DISPATCH') await loadSource()
  else await open('RECEIPT')
}
function clearPending(): boolean {
  if (!isCurrent()) return false
  try {
    if (pendingRaw === null || !owned.removeIfUnchanged(pendingRaw)) {
      storageError.value = true; storageReason.value = '本地待核对记录已被其他页面更新，未清理新记录。请刷新后人工核对原请求。'
      message.value = storageReason.value; return false
    }
    pending.value = null; pendingRaw = null; return true
  } catch (cause) {
    if (isCancel(cause) || !isCurrent()) return false
    storageError.value = true; message.value = '业务结果已确认，但本地待核对记录未能清理，请恢复浏览器存储后刷新。'; return false
  }
}
function containsRequest(order: TubeOrderDetail, action: TubePlanPendingAction) {
  if (action.kind === 'CORRECTION') {
    const result = order.record_correction, input = action.payload
    return Boolean(result?.id && result.created_at && result.client_request_id === input.client_request_id
      && result.record_kind === input.record_kind && result.record_id === input.record_id && result.operation === input.operation)
  }
  return (action.kind === 'DISPATCH' ? order.dispatch_records : order.receipt_records)?.some(record => record.client_request_id === action.payload.client_request_id) === true
}
function preparedCorrection(order: TubeOrderDetail) {
  if (!isCurrent() || props.blocked || mode.value || pending.value || order.id !== ownedOrderId || !order.is_plan || !order.etag) return
  correctionOrder.value = order; correctionRefreshRequired.value = false; message.value = ''; emit('updated', order)
}
function finishCorrection(result: TubeOrderDetail, action: TubePlanPendingAction) {
  if (action.kind === 'CORRECTION' && action.request_conflict) throw new Error('此请求编号已对应其他更正内容，不能据共有回执确认本次填写内容，请人工核对。')
  if (action.kind !== 'CORRECTION' || result.id !== action.order_id || !result.is_plan || !result.etag || !containsRequest(result, action)) throw new Error('更正回执与原请求不一致，已保留请求编号，请核对本次提交。')
  if (!clearPending()) return
  message.value = ''; correctionRefreshRequired.value = false; correctionOrder.value = null
  records.value?.completeCorrection?.(); correctionActive.value = false; emit('updated', result)
  if (!isCurrent()) return
  ElMessage.success(action.payload.operation === 'DELETE' ? '整次记录已删除，库存和总单进度已更新。' : '记录已调整，库存和总单进度已更新。')
  if (props.actionOnly) emit('closed')
}
function preserveCorrectionConflict(action: Extract<TubePlanPendingAction, { kind: 'CORRECTION' }>) {
  action.request_conflict = true
  try {
    if (pendingRaw === null || owned.read() !== pendingRaw) {
      storageError.value = true; storageReason.value = '本地待核对请求已被其他页面更新，未覆盖新记录。请人工核对请求编号冲突。'; return
    }
    const raw = JSON.stringify(action); owned.write(raw); pendingRaw = raw
  } catch (cause) {
    if (isCancel(cause) || !isCurrent()) return
    storageError.value = true; storageReason.value = '请求编号存在内容冲突，但冲突标记未能写入本地存储。已停止自动核对，请保留本页并人工核对原请求。'
  }
}
async function checkCorrection() {
  const action = pending.value
  if (action?.kind !== 'CORRECTION' || !isCurrent() || props.blocked || saving.value || checkingPending.value || loading.value || storageError.value || !storageAvailable()) return
  const sequence = ++requestSequence
  const current = () => isCurrent() && !props.blocked && sequence === requestSequence
  checkingPending.value = true; message.value = ''
  try {
    owned.assertCurrent()
    const result = await findTubePlanRecordCorrection(action.order_id, action.payload.client_request_id, props.warehouse)
    if (current()) {
      if (action.request_conflict) message.value = '该请求编号已对应其他更正内容，当前填写内容不能据此确认。请人工核对；原请求编号和参数已保留，不会自动重放。'
      else finishCorrection(result, action)
    }
  } catch (cause) {
    if (!current() || isCancel(cause)) return
    message.value = `${isAxiosError(cause) && cause.response?.status === 404 ? '尚未查到本次更正回执。' : errorText(cause, '本次更正结果仍未确认。')} ${action.request_conflict ? '请求编号存在内容冲突，已保留原参数，请人工核对，不会自动重放。' : '已保留原请求编号，可再次核对或按原请求重试。'}`
  } finally { if (current()) checkingPending.value = false }
}
async function postCorrection(action: Extract<TubePlanPendingAction, { kind: 'CORRECTION' }>) {
  const sequence = ++requestSequence
  const current = () => isCurrent() && !props.blocked && sequence === requestSequence
  saving.value = true; message.value = ''
  let checkConflict = false
  try {
    owned.assertCurrent()
    const result = await correctTubePlanRecord(action.order_id, action.payload, action.etag)
    if (current()) finishCorrection(result, action)
  } catch (cause) {
    if (!current() || isCancel(cause)) return
    const status = isAxiosError(cause) ? cause.response?.status : undefined
    const idempotencyConflict = isAxiosError(cause) && cause.response?.data?.error?.code === 'IDEMPOTENCY_CONFLICT'
    if (status && [400, 409, 412, 428].includes(status) && !idempotencyConflict) {
      if (!clearPending()) return
      correctionRefreshRequired.value = true
      message.value = `${errorText(cause, '本次更正未保存。')} 已保留填写内容，请重新核对后再保存。`
    } else {
      message.value = `${errorText(cause, '本次更正结果未知。')} 已保留原请求编号，请核对本次提交或按原请求重试。`
      checkConflict = idempotencyConflict
      if (idempotencyConflict) preserveCorrectionConflict(action)
    }
  } finally { if (current()) saving.value = false }
  if (current() && checkConflict) await checkCorrection()
}
async function submitCorrection(payload: TubePlanRecordCorrectionDraft, etag: string) {
  if (!isCurrent() || props.blocked || !props.warehouse || mode.value || loading.value || saving.value || checkingPending.value || pending.value || storageError.value || !storageAvailable()) return
  const latest = correctionOrder.value
  if (!correctionActive.value || correctionRefreshRequired.value || !latest || latest.etag !== etag || latest.status === 'CANCELLED'
    || !(payload.record_kind === 'DISPATCH' ? latest.permissions.can_dispatch && latest.permissions.can_correct_dispatch === true
      : latest.permissions.can_receive && latest.permissions.can_correct_receive === true)) return
  const record = (payload.record_kind === 'DISPATCH' ? latest.dispatch_records : latest.receipt_records)?.find(item => item.id === payload.record_id)
  if (!record || !['UPDATE', 'DELETE'].includes(payload.operation)) { message.value = '原记录不完整，请重新核对。'; return }
  if (payload.operation === 'UPDATE') {
    const original = new Set(record.lines.map(line => line.component_identity))
    if (!/^\d{4}-\d{2}-\d{2}$/.test(payload.business_date)
      || !payload.lines.length || original.size !== record.lines.length || payload.lines.length !== original.size
      || new Set(payload.lines.map(line => line.component_identity)).size !== original.size
      || payload.lines.some(line => !original.has(line.component_identity) || wholeTubeQuantity(line.quantity) === null || Number(line.quantity) <= 0)) {
      message.value = '请保留全部原部件，填写正整数数量和业务日期。'; return
    }
  }
  const action: TubePlanPendingAction = { kind: 'CORRECTION', order_id: ownedOrderId, etag, payload: { ...payload, client_request_id: createClientUuid() } }
  await persistAction(action)
}
async function persistAction(action: TubePlanPendingAction) {
  try {
    if (owned.read() !== null) { message.value = '其他页面有待核对提交，请刷新后核对原请求。'; return }
    const raw = JSON.stringify(action); owned.write(raw); pendingRaw = raw
  } catch (cause) { if (isCancel(cause) || !isCurrent()) return; storageError.value = true; message.value = '无法保存请求编号，本次尚未提交。请恢复浏览器存储后重试。'; return }
  pending.value = action
  await postPending()
}
async function postPending() {
  const action = pending.value
  if (!action || !isCurrent() || props.blocked || loading.value || checkingPending.value || saving.value || storageError.value || !storageAvailable()) return
  if (action.kind === 'CORRECTION') {
    if (action.request_conflict) { message.value = '该请求编号存在内容冲突，原参数已保留，请人工核对，不能再次重放。'; return }
    await postCorrection(action); return
  }
  saving.value = true; message.value = ''
  try {
    owned.assertCurrent()
    const result = action.kind === 'DISPATCH'
      ? await dispatchTubePlan(action.order_id, action.payload, action.etag)
      : await receiveTubePlan(action.order_id, action.payload, action.etag)
    if (!isCurrent()) return
    if (result.id !== action.order_id || !result.is_plan || !result.etag || !containsRequest(result, action)) throw new Error('返回结果不完整，请核对原请求。')
    if (!clearPending()) return
    finished.value = true
    emit('updated', result)
    if (!isCurrent()) return
    mode.value = ''; ElMessage.success(action.kind === 'DISPATCH' ? '本次实际外发已登记。' : '本次入库已登记，总单进度已更新。')
    if (props.actionOnly) emit('closed')
  } catch (cause) {
    if (isCancel(cause) || !isCurrent()) return
    const status = isAxiosError(cause) ? cause.response?.status : undefined
    if (status === 403 || status === 404) {
      // 权限或入口拒绝重试不能证明前一次在途请求未写入，保留原编号继续核对。
      message.value = `${errorText(cause, '当前无权核对该总单。')} 原提交结果仍需核对，已保留请求编号。`
    } else if (status && [400, 409, 412, 428].includes(status)) {
      if (!clearPending()) return
      message.value = errorText(cause, '本次未能保存，请核对后重试。')
      if ([409, 412, 428].includes(status)) {
        try {
          owned.assertCurrent()
          const latest = await fetchTubeOrder(action.order_id, props.warehouse)
          if (!isCurrent()) return
          emit('updated', latest)
        } catch (refreshCause) {
          if (isCancel(refreshCause) || !isCurrent()) return
          message.value += ` ${errorText(refreshCause, '刷新总单失败，请稍后重试。')}`
        }
      }
    } else {
      // 结果未知时保留原payload和请求编号，不能重新生成一次收发。
      message.value = '提交结果尚未确认。请点击“核对本次提交”，使用原请求编号重试；系统不会重复扣库或入库。'
    }
  } finally { if (isCurrent()) saving.value = false }
}
function partQuantityError(basis: TubePieceSource | TubeSourceRow, row: EntryRow, kind: TubeSourceKind) {
  const { id, name, quantity: requested } = row
  if (basis.blockers.length) return basis.blockers.join('；')
  if (Number(requested) <= Number(basis.max_quantity)) return ''
  if (kind === 'PROCESSOR') return `${name}：丝印厂待交 ${number(basis.max_quantity)} ${basis.unit}。`
  if ('screen_print_required' in basis && basis.screen_print_required) {
    return kind === 'CUTTING'
      ? `${name}须从已丝印裁片库存发出，当前已丝印可用 ${number(basis.printed_available_quantity)} ${basis.unit}。`
      : `${name}：当前库区已丝印可发 ${number(basis.max_quantity)} ${basis.unit}。`
  }
  if (kind !== 'CUTTING' || !('parent_component_identity' in basis)) return `${name}：来源可用数量不足。`

  const remaining = dispatchRemaining(id)
  if (Number(requested) > remaining) {
    return `${name}：本单已发 ${number(sent(id))} ${basis.unit}，剩余可发 ${number(remaining)} ${basis.unit}。`
  }
  const reason = `${name}：车间可直发 ${number(basis.max_quantity)} ${basis.unit}。`
  const stock = basis.stock_zones?.find(item => Number(item.available_quantity) >= Number(requested)
    && zonesForSource('PUBLIC_PIECE').some(zone => zone.id === item.zone_id))
  const stockZone = stock && zoneName(stock.zone_id)
  if (stockZone) {
    const guidance = perLineSources.value ? `请在本行选择「${stockZone}」` : `请在本单改选「裁片库存」，来源库区选「${stockZone}」`
    return `${reason}${guidance}（可发 ${number(stock.available_quantity)} ${basis.unit}）。`
  }
  return `${reason}本次填写 ${number(requested)} ${basis.unit}，请核对数量。`
}

function dispatchQuantityError(basis: TubePieceSource | TubeSourceRow, row: EntryRow, kind: TubeSourceKind) {
  const issue = partFlow.value
    ? partQuantityError(basis, row, kind)
    : tubeQuantityError(row.quantity, basis as TubeSourceRow, kind === 'RAW_PIPE', unit.value)
  if (issue) {
    const stockShortage = tubeDispatch.value && kind === 'PUBLIC_SEMI' && !basis.blockers.length && Number(row.quantity) > Number(basis.max_quantity)
    return stockShortage
      ? `${row.name}：当前库区可用 ${number(basis.max_quantity)} 支，本次填写 ${number(row.quantity)} 支。请调整数量或更换库区。`
      : issue
  }
  const remaining = dispatchRemaining(row.id)
  return Number(row.quantity) > remaining
    ? `${row.name}：本次最多可发 ${number(remaining)} ${entryUnit(row.id)}，累计外发不能超过总单填写数量。`
    : ''
}
function sewingQuantityHint(row: EntryRow) {
  if (quantityIssueRow.value === row.id) return message.value
  if (!row.quantity.trim() || loading.value) return ''
  const quantity = wholeTubeQuantity(row.quantity)
  if (quantity === null) return '实际数量须为非负整数。'
  if (!quantity) return ''
  const kind = perLineSources.value ? rowSourceByKey.value.get(row.sourceKey)?.kind : source.value
  const current = entryContext(row)
  const basis = dispatchBasis(current, row.component)
  return kind && current?.ready && basis ? dispatchQuantityError(basis, row, kind) : ''
}

function hasRemaining(id: string) {
  if (mode.value === 'DISPATCH') return dispatchRemaining(id) > 0
  return printPieces.value ? processorRemaining(id) > 0 : Number(planned(id)) > Number(received(id))
}
const setsReady = computed(() => Boolean(props.groupEntry && (printPieces.value || inputMode.value || showReceiptDemand.value)
  && !locked.value && (mode.value === 'DISPATCH' ? context.value : mode.value === 'RECEIPT' && receiptPreview.value)))
const setRows = computed(() => {
  if (!setsReady.value) return []
  const count = Number(props.order.quantity)
  if (!Number.isSafeInteger(count) || count <= 0) return []
  // 订单可能只外发部分数量。按该颜色的完整 BOM 算单耗，车缝发出再换算成每个部位所需的裁片。
  const lines = new Map(props.order.lines.map(line => [line.component_identity, line]))
  const inputs = new Map(props.order.inputs?.map(piece => [piece.component_identity, piece]))
  // 分库区和丝印厂直送的裁片在 printedRows 中，由经办人按实际来源填写。
  return entryRows.value.map(row => {
    const piece = inputMode.value ? inputs.get(row.component) : undefined
    const line = lines.get(piece ? piece.parent_component_identity : row.component)
    const required = Number(line?.bom_quantity ?? line?.order_required)
    const pieces = inputMode.value ? Number(piece?.pieces_per_part) : 1
    const usage = Number.isSafeInteger(required) && required > 0 && required % count === 0
      && Number.isSafeInteger(pieces) && pieces > 0 ? String(BigInt(required / count) * BigInt(pieces)) : ''
    return { row, bom_line_id: row.id, usage }
  })
})
const { setCount, setError, canFillSets, changeSets: fillSets } = receiptSetFields(
  setRows, ({ row }) => hasRemaining(row.id), ({ row }) => row.quantity,
  ({ row }, value) => {
    row.quantity = value
    if (quantityIssueRow.value === row.id) clearQuantityIssue()
  },
)
function changeSets(value: string) {
  if (canFillSets.value) fillSets(value)
}
function focusEntryQuantity() {
  quantityFocusRequested.value = true
}
// 选色时库存或入库预览可能还在加载。切色后旧请求不能抢走焦点。
watch([quantityFocusRequested, locked, mode], ([requested, disabled, action]) => {
  if (!requested || disabled || !action) return
  quantityFocusRequested.value = false
  const selector = 'input[inputmode="numeric"]:not(:disabled)'
  const input = entryTable.value?.querySelector<HTMLInputElement>(`[data-remaining] ${selector}`)
    ?? printedTable.value?.querySelector<HTMLInputElement>(selector)
    ?? entryTable.value?.querySelector<HTMLInputElement>(selector)
  if (input?.closest('[inert]')) return
  input?.focus()
  input?.select()
}, { flush: 'post' })

function showQuantityIssue(rowId: string | undefined, detail: string) {
  message.value = detail
  if ((!tubeDispatch.value && !inputMode.value) || !rowId) return
  quantityIssueRow.value = rowId
  void nextTick(() => {
    for (const table of [entryTable.value, printedTable.value, materialTable.value]) {
      const input = table?.querySelector<HTMLInputElement>('[data-quantity-issue] input:not(:disabled)')
      if (input) { input.focus(); break }
    }
  })
}

function clearQuantityIssue() {
  if (!quantityIssueRow.value) return
  quantityIssueRow.value = ''
  message.value = ''
}

function dispatchBatch(groups: Map<string, TubePlanDispatchBatch>, kind: TubeSourceKind, zoneId: string | null) {
  const key = dispatchSourceKey(kind, zoneId)
  let batch = groups.get(key)
  if (!batch) {
    batch = { source_kind: kind, zone_id: zoneId, lines: [], ...(inputMode.value ? { inputs: [] } : {}) }
    groups.set(key, batch)
  }
  return batch
}

function addPrintedDispatchRows(groups: Map<string, TubePlanDispatchBatch>) {
  for (const { row, warehouses, processor: origin } of printedRows.value) {
    const stock = warehouses.map(item => ({ ...item, quantity: wholeTubeQuantity(row.printedStock[item.zone_id]?.trim() || '0') }))
    const processor = wholeTubeQuantity(row.printedProcessor?.trim() || '0')
    const invalidStock = stock.find(item => item.quantity === null)
    if (processor === null || invalidStock) {
      showQuantityIssue(invalidStock ? row.id + ':' + invalidStock.zone_id : row.id, `${row.name}：请填写非负整数。`)
      return false
    }
    const total = stock.reduce((sum, item) => sum + (item.quantity ?? 0), processor)
    if (!total) continue
    if (total > dispatchRemaining(row.id)) {
      const fromStock = stock.find(item => item.quantity)
      showQuantityIssue(processor || !fromStock ? row.id : row.id + ':' + fromStock.zone_id,
        `${row.name}：入库发出和加工点发出合计最多 ${number(dispatchRemaining(row.id))} ${entryUnit(row.id)}。`)
      return false
    }
    for (const item of stock) {
      if (!item.quantity) continue
      if (!item.zone_id || item.quantity > Number(item.available_quantity)) {
        showQuantityIssue(row.id + ':' + item.zone_id, `${row.name}：${zoneName(item.zone_id) || '回仓库存'}可发 ${number(item.available_quantity)} ${entryUnit(row.id)}。`)
        return false
      }
      dispatchBatch(groups, 'PUBLIC_PIECE', item.zone_id).inputs!.push({ component_identity: row.component, quantity: String(item.quantity) })
    }
    if (processor && (!origin || processor > Number(origin.available_quantity))) {
      showQuantityIssue(row.id, `${row.name}：本次加工点发出超过待交数量。`)
      return false
    }
    if (processor && origin) dispatchBatch(groups, 'PROCESSOR', null).inputs!.push({
      component_identity: row.component, quantity: String(processor), print_order_line_id: origin.order_line_id,
    })
  }
  return true
}

function dispatchBatches(rows: EntryRow[]) {
  const groups = new Map<string, TubePlanDispatchBatch>()
  for (const row of rows) {
    const selection = rowSourceByKey.value.get(row.sourceKey)
    const kind = perLineSources.value ? selection?.kind : source.value
    const zoneId = perLineSources.value ? selection?.zoneId ?? null : direct.value ? null : zone.value
    const current = entryContext(row)
    if (!kind || (!isDirectSource(kind) && !zoneId)) {
      showQuantityIssue(row.id, perLineSources.value ? `${row.name}：请选本行的发料来源或库区。` : '请先选择并核对实际发货来源。')
      return null
    }
    if (!current?.ready) {
      const reason = current?.blockers.join('；') || `${row.name}：请重新加载并核对发料来源。`
      showQuantityIssue(inputMode.value ? row.id : undefined, reason)
      return null
    }
    const basis = dispatchBasis(current, row.component)
    if (!basis) { showQuantityIssue(inputMode.value ? row.id : undefined, `${row.name}：当前来源没有该部件。`); return null }
    const issue = dispatchQuantityError(basis, row, kind)
    if (issue) {
      showQuantityIssue(row.id, issue)
      return null
    }
    if (!current.factories.some(factory => factory.id === row.factory)) {
      message.value = `${row.name}：总单指定的加工厂当前不可用，请核对总单。`
      return null
    }
    const batch = dispatchBatch(groups, kind, zoneId)
    const entry = { component_identity: row.component, quantity: row.quantity.trim() }
    if (inputMode.value) {
      batch.inputs!.push({ ...entry, ...(kind === 'PROCESSOR' ? { print_order_line_id: processorSources.value.get(row.component)!.order_line_id } : {}) })
    } else {
      batch.lines.push({ ...entry, factory_id: row.factory })
    }
  }
  if (!addPrintedDispatchRows(groups)) return null
  return [...groups.values()]
}

function addDispatchMaterials(batches: TubePlanDispatchBatch[]) {
  const materials = materialEntries.value.filter(row => !row.externalSupply && row.quantity.trim() && Number(row.quantity) !== 0)
  if (!materials.length) return true
  const batch = batches.find(item => item.source_kind !== 'PROCESSOR')
  if (!batch) {
    message.value = '加工点直送只登记裁片，请随仓库或车间实际发料登记辅料。'
    return false
  }
  for (const row of materials) {
    const basis = materialSource(row.id)
    const sourceZone = basis?.zones.find(item => item.zone_id === row.zone)
    if (!partFlow.value && (!materialFactory(row.id) || materialFactory(row.id)?.id !== row.factory)) {
      message.value = `${row.name}：总单未指定唯一加工厂。`
      return false
    }
    if (!/^\d+(?:\.\d{1,4})?$/.test(row.quantity.trim()) || !sourceZone || Number(row.quantity) > Number(sourceZone.available_quantity)
      || !materialFactoryChoices.value.some(factory => factory.id === row.factory)) {
      showQuantityIssue(inputMode.value ? row.id : undefined, `${row.name}：请核对辅料数量、总单加工厂和来源库区库存。`)
      return false
    }
  }
  batch.material_source_revision = context.value?.material_source_revision
  batch.materials = materials.map(row => ({ bom_line_id: row.id, quantity: row.quantity.trim(), factory_id: row.factory, zone_id: row.zone }))
  return true
}

function prepareEntry(groupZone?: string) {
  if (locked.value || !mode.value || (mode.value === 'DISPATCH' ? !canDispatch.value : !canReceive.value)) {
    return { error: '产品的收发资料尚未就绪，请重新核对。' }
  }
  if (setError.value) return { error: setError.value }
  message.value = ''; quantityIssueRow.value = ''
  const positive = entryRows.value.filter(row => Number(row.quantity) > 0)
  const invalid = entryRows.value.find(row => row.quantity.trim() && wholeTubeQuantity(row.quantity) === null)
  if (invalid) { showQuantityIssue(invalid.id, '实际数量须为非负整数。'); return { error: message.value } }
  if (mode.value === 'DISPATCH') {
    if (processorDispatch.value && !sourceFactory.value && (!props.groupEntry || positive.length)) return { error: '请选择来源丝印厂。' }
    const batches = dispatchBatches(positive)
    return batches ? { batches } : { error: message.value }
  }
  const destination = (row: EntryRow) => sewingReceipt.value ? groupZone ?? sewingZone.value : row.zone
  if (positive.length && (!receiptPreview.value?.can_receive || !warehouseId.value)) return { error: '请核对入库权限并选择目标仓库。' }
  for (const row of positive) {
    if (printPieces.value && Number(row.quantity) > processorRemaining(row.id)) return { error: row.name + '：本次回仓不能超过丝印厂待交数量 ' + number(processorRemaining(row.id)) + ' ' + entryUnit(row.id) + '。' }
    if (!receiptZones.value.some(item => item.id === destination(row))) return { error: row.name + '：请选择入库库区。' }
  }
  return { lines: positive.map(row => ({ order_line_id: row.id, received_quantity: row.quantity.trim(), zone_id: destination(row) })) }
}
const powderEntries = computed(() => cutting.value ? [] : entries.value.map(row => {
  const line = props.order.lines.find(item => item.id === row.id)!
  const dispatch = mode.value === 'DISPATCH'
  const basis = dispatchBasis(entryContext(row), row.component) as TubeSourceRow | undefined
  const kind = perLineSources.value ? rowSourceByKey.value.get(row.sourceKey)?.kind : source.value
  const step = dispatch && kind === 'RAW_PIPE' ? Number(basis?.pieces_per_bar || 1) : 1
  const remaining = dispatch ? dispatchRemaining(row.id) : Math.max(Number(line.quantity) - Number(received(row.id)), 0)
  const metal = metalLimits.value.get(row.id)
  return {
    line, row, remaining, step, done: Number(dispatch ? sent(row.id) : received(row.id)),
    capacity: metal?.capacity ?? (dispatch ? Math.min(remaining, Number(basis?.max_quantity || 0)) : Infinity),
    metalReason: metal?.reason,
    pool: dispatch && kind !== 'METAL' ? basis?.input_stock_key : null,
    poolLimit: dispatch && kind !== 'METAL' && basis?.pool_available != null ? Number(basis.pool_available) * step : Infinity,
    location: dispatch ? perLineSources.value ? row.sourceKey : dispatchSourceKey(source.value, zone.value || null) : row.zone,
    locations: dispatch ? rowSources.value.map(s => ({ id: s.key, name: s.label })) : receiptZones.value,
    disabled: locked.value, hint: message.value,
    async changeLocation(id: string) {
      if (!dispatch) row.zone = id
      else if (perLineSources.value) await changeRowSource(row, id)
      else {
        const selection = rowSourceByKey.value.get(id)
        if (selection) { source.value = selection.kind; zone.value = selection.zoneId || ''; await loadSource() }
      }
    },
  }
}))
// 新前端的操作引导按这份状态说明还差什么，只读不改
const finished = ref(false)
const entryState = computed(() => {
  const dispatch = mode.value === 'DISPATCH'
  const sourceMissing = dispatch && !perLineSources.value ? [
    ...(processorDispatch.value && !sourceFactory.value ? ['来源丝印厂'] : []),
    ...(!direct.value && !zone.value && (!splitPrinted.value || entryRows.value.length) ? ['实际来源库区'] : []),
  ] : []
  const placeMissing = mode.value === 'RECEIPT' && !props.groupEntry ? [
    ...(!warehouseId.value ? ['入库仓库'] : []),
    ...(sewingReceipt.value && !sewingZone.value ? ['入库库区'] : []),
  ] : []
  return {
    mode: mode.value, busy: Boolean(loading.value || saving.value || checkingPending.value || props.blocked), finished: finished.value,
    pending: Boolean(pending.value), blocked: mode.value ? '' : actionUnavailable.value, issue: message.value,
    colors: undefined as { label: string; count: number } | undefined,
    missing: [...sourceMissing, ...placeMissing], perLineSources: perLineSources.value, filled: hasEntryQuantity.value,
    rows: entryRows.value.map(row => {
      const label = row.fieldLabel ?? row.name
      const field = dispatch ? perLineSources.value && !row.sourceKey ? label + '发料来源' : ''
        : rowReceiptZone.value && !row.zone ? row.name + '入库库区' : ''
      return { id: row.id, name: label, quantity: row.quantity.trim(), unit: entryUnit(row.id), missing: Number(row.quantity) > 0 ? field : '',
        invalid: Boolean(row.quantity.trim()) && wholeTubeQuantity(row.quantity) === null }
    }),
  }
})
export type OutsourcingEntryState = typeof entryState.value
defineExpose({
  entryState,
  prepareEntry, hasDispatchQuantity, powderEntries, focusEntryQuantity, sewingFieldIssue, receiptZones,
  setCount, setError, canFillSets, changeSets, setsReady, hasEntryQuantity,
})
watch(() => props.groupWarehouse, value => {
  if (props.groupEntry && receiptPreview.value && value !== warehouseId.value) changeReceiptWarehouse(value || '')
})

async function submit() {
  if (props.groupEntry || !storageAvailable() || locked.value || !mode.value) return
  if (!date.value) { message.value = '请填写本次实际日期。'; return }
  const draft = prepareEntry()
  if (draft.error !== undefined) { message.value = draft.error; return }
  if (!(draft.batches?.length || draft.lines?.length)) {
    const first = tubeDispatch.value ? entries.value.find(row => dispatchRemaining(row.id) > 0) || entries.value[0] : undefined
    showQuantityIssue(first?.id, tubeDispatch.value ? '请在「本次外发」填写实际发出的支数。' : '请至少填写一个部件的实际数量。')
    return
  }
  let action: TubePlanPendingAction
  if (draft.batches) {
    if (!addDispatchMaterials(draft.batches)) return
    action = { kind: 'DISPATCH', order_id: props.order.id, etag: props.order.etag, payload: {
      client_request_id: createClientUuid(), actual_dispatch_date: date.value, remark: remark.value.trim(),
      ...(draft.batches.length === 1 ? draft.batches[0]! : { batches: draft.batches }),
    } }
  } else {
    action = { kind: 'RECEIPT', order_id: props.order.id, etag: props.order.etag, payload: {
      client_request_id: createClientUuid(), receipt_date: date.value, warehouse_id: warehouseId.value, remark: remark.value.trim(),
      lines: draft.lines!,
    } }
  }
  await persistAction(action)
}
onMounted(async () => {
  if (props.groupEntry) { await open(requestedMode.value); return }
  if (props.readOnly || props.groupMember) return
  if (!storageAvailable()) return
  try {
    const raw = owned.read(); pendingRaw = raw
    if (raw === null) {
      if (props.entryAction === 'dispatch') await open('DISPATCH')
      else if (props.entryAction === 'return') await open('RECEIPT')
      return
    }
    const action = JSON.parse(raw) as TubePlanPendingAction
    if (action.order_id !== props.order.id || !['DISPATCH', 'RECEIPT', 'CORRECTION'].includes(action.kind) || typeof action.etag !== 'string' || !action.etag
      || typeof action.payload?.client_request_id !== 'string' || !action.payload.client_request_id) throw new Error('待核对记录不完整')
    if (action.kind === 'CORRECTION') {
      const input = action.payload
      if ((action.request_conflict !== undefined && typeof action.request_conflict !== 'boolean')
        || !['DISPATCH', 'RECEIPT'].includes(input.record_kind) || typeof input.record_id !== 'string' || !input.record_id || !['UPDATE', 'DELETE'].includes(input.operation)
        || (input.operation === 'UPDATE' && (typeof input.business_date !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(input.business_date)
          || !Array.isArray(input.lines) || !input.lines.length
          || input.lines.some(line => typeof line.component_identity !== 'string' || !line.component_identity || typeof line.quantity !== 'string' || wholeTubeQuantity(line.quantity) === null || Number(line.quantity) <= 0)
          || new Set(input.lines.map(line => line.component_identity)).size !== input.lines.length))) throw new Error('待核对更正记录不完整')
    } else if (action.kind === 'DISPATCH' && action.payload.batches !== undefined) {
      if (!Array.isArray(action.payload.batches) || !action.payload.batches.length
        || action.payload.batches.some(batch => {
          const rows = batch?.inputs?.length ? batch.inputs : batch?.lines
          return !Array.isArray(rows) || !rows.length || rows.some(row => !row?.component_identity
            || typeof row.quantity !== 'string' || wholeTubeQuantity(row.quantity) === null || Number(row.quantity) <= 0)
        })) throw new Error('待核对的分来源发料明细不完整')
    } else if (action.kind === 'DISPATCH' && action.payload.inputs?.length) {
      if (!Array.isArray(action.payload.inputs) || action.payload.inputs.some(row => !row.component_identity || typeof row.quantity !== 'string' || wholeTubeQuantity(row.quantity) === null || Number(row.quantity) <= 0)) throw new Error('待核对裁片投入不完整')
    } else if (!Array.isArray(action.payload.lines) || !action.payload.lines.length) throw new Error('待核对记录不完整')
    pending.value = action
    if (action.kind === 'CORRECTION') { await checkCorrection(); return }
    checkingPending.value = true
    owned.assertCurrent()
    const latest = await fetchTubeOrder(ownedOrderId, props.warehouse)
    if (!isCurrent()) return
    if (containsRequest(latest, action)) { if (!clearPending()) return }
    else message.value = '上次提交结果尚未确认，请核对本次提交。'
    emit('updated', latest)
  } catch (cause) {
    if (isCancel(cause) || !isCurrent()) return
    if (!pending.value) storageError.value = true
    message.value = errorText(cause, '待核对记录读取失败，请先核对原业务结果。')
  } finally { if (isCurrent()) checkingPending.value = false }
})
watch([identityBlocked, () => props.blocked], ([identityChanged, blocked]) => {
  if (!identityChanged && !blocked) return
  requestSequence += 1; mode.value = ''; loading.value = false; saving.value = false; checkingPending.value = false
  entries.value = []; materialEntries.value = []; context.value = null; sourceContexts.value.clear(); receiptPreview.value = null; remark.value = ''
  correctionActive.value = false; correctionOrder.value = null; message.value = ''; quantityIssueRow.value = ''
  quantityEditing.value = false; quantityOrder.value = null; quantityValues.value = {}; quantityError.value = ''; quantityRefreshRequired.value = false
}, { flush: 'sync' })
function selectEditProduct(id: string) {
  editProduct.value = id
  quantityOrder.value = null
  quantityValues.value = {}
  priceValues.value = {}
  void loadQuantityEditor()
}
onBeforeUnmount(() => { disposed = true; requestSequence += 1 })
</script>

<template>
  <div v-if="!actionOnly" class="plan-detail">
    <ElAlert v-if="identityBlocked" title="身份尚未核验或已变化，已暂停本页操作。请核验身份后重新打开本页。" type="warning" :closable="false" />
    <ElAlert v-if="storageError" :title="storageReason" type="warning" :closable="false" />
    <ElAlert v-if="message && !mode" :title="message" type="warning" :closable="false" />
    <section class="panel">
      <div class="section-heading">
        <h2>{{ printMembers || (workshopMembers && printPieces) ? '丝印外发单' : [order.product_name, order.craft_name].join(' · ') }}</h2>
        <div :class="{ 'group-plan-actions': groupMember }">
          <slot name="product-select" />
          <ElButton v-if="!readOnly && !printPieces && !warehouse && mayEdit" :disabled="!canEditQuantity" @click="openQuantityEditor">{{ partFlow ? '编辑计划数量与单价' : '编辑计划数量' }}</ElButton>
          <slot v-if="groupMember" name="group-actions" />
          <ElButton v-else-if="!readOnly && !warehouse && order.permissions.can_cancel" :disabled="locked" @click="!identityBlocked && emit('cancel')">取消委外总单</ElButton>
          <ElButton :icon="Refresh" :disabled="locked" @click="!identityBlocked && emit('refresh')">刷新</ElButton>
        </div>
      </div>
      <div class="plan-context"><span>生产任务 <strong>{{ order.task_number || '—' }}</strong></span><span>外发单号 {{ order.order_number }}</span><span v-if="partFlow && !warehouse">计划加工金额 <strong>{{ workshopPlannedAmount }}</strong></span><span>计划发出 {{ order.planned_dispatch_date }}</span><span>预计回货 {{ order.expected_return_date }}</span><span v-if="printPieces" title="按各裁片回仓和直送车缝厂的合计数量计算，每项最多计至 BOM 需求量">丝印进度 <strong>{{ printProgress }}</strong></span><span v-if="workshopMembers && !printPieces">产品颜色 {{ workshopColors }}</span><span v-if="groupMember && !printMembers && !(workshopMembers && printPieces)">产品状态 <strong>{{ workshopStatuses || statusLabel || tubeOrderStatusLabel(order.status, true, printPieces) }}</strong></span></div>
      <div v-if="printMembers || (workshopMembers && printPieces)" class="tube-detail-table-wrap"><table class="tube-detail-table">
        <thead><tr><th>产品及颜色</th><th>产品状态</th><th>BOM需求</th><th>应印裁片</th><th>累计实发</th><th>累计回仓</th><th>直送车缝厂</th><th>丝印厂待交</th><th v-if="!warehouse">实际回货金额</th></tr></thead>
        <tbody><tr v-if="workshopMembers"><td>{{ workshopColors }}</td><td>{{ workshopStatuses }}</td>
          <td>{{ totalText('bom_quantity') }}</td><td>{{ totalText('planned_quantity') }}</td><td>{{ totalText('dispatched_quantity') }}</td>
          <td>{{ totalText('received_quantity') }}</td><td>{{ totalText('transferred_quantity') }}</td><td>{{ totalText('receivable_quantity') }}</td>
          <td>{{ formatOutsourcingMoney(overviewReceiptAmount) }} 元<small v-if="unknownReceiptAmount"> + 未知</small></td></tr>
        <tr v-for="member in printMembers" :key="member.id">
          <td>{{ printMemberNames.get(member.id) }}</td><td>{{ tubeOrderStatusLabel(member.status, true, true) }}</td>
          <td>{{ totalText('bom_quantity', member) }}</td><td>{{ totalText('planned_quantity', member) }}</td><td>{{ totalText('dispatched_quantity', member) }}</td>
          <td>{{ totalText('received_quantity', member) }}</td><td>{{ totalText('transferred_quantity', member) }}</td><td>{{ totalText('receivable_quantity', member) }}</td>
          <td v-if="!warehouse">{{ formatOutsourcingMoney(member.plan_summary?.received_amount) }} 元<small v-if="member.plan_summary?.has_unknown_receipt_amount"> + 未知</small></td>
        </tr></tbody>
      </table></div>
      <div v-else-if="partFlow" class="plan-summary">
        <div><span>BOM需求</span><strong>{{ totalText('bom_quantity') }}</strong></div>
        <div><span>{{ printPieces ? '应印裁片' : '目标部位' }}</span><strong>{{ totalText('planned_quantity') }}</strong></div>
        <div><span>累计实际外发</span><strong>{{ totalText('dispatched_quantity') }}</strong></div>
        <div><span>{{ printPieces ? '累计回仓' : '累计入库' }}</span><strong>{{ totalText('received_quantity') }}</strong></div>
        <template v-if="printPieces"><div><span>直送车缝厂</span><strong>{{ totalText('transferred_quantity') }}</strong></div><div><span>丝印厂待交</span><strong>{{ totalText('receivable_quantity') }}</strong></div></template>
        <div v-if="!warehouse"><span>实际回货金额</span><strong>{{ formatOutsourcingMoney(overviewReceiptAmount) }} 元</strong><small v-if="unknownReceiptAmount">另有历史回货费用未知</small><small v-else-if="order.fees_deferred">未填写单价，后续回货费用未知</small></div>
      </div>
      <div v-else class="plan-summary">
        <div><span>BOM数量</span><strong>{{ number(summary?.bom_quantity) }} {{ unit }}</strong></div>
        <div><span>计划委外</span><strong>{{ number(summary?.planned_quantity) }} {{ unit }}</strong></div>
        <div><span>累计实际外发</span><strong>{{ number(summary?.dispatched_quantity) }} {{ unit }}</strong><small>外发进度 {{ number(summary?.dispatch_progress) }}%</small></div>
        <div><span>累计入库</span><strong>{{ number(summary?.received_quantity) }} {{ unit }}</strong></div>
        <div><span>入库进度</span><strong>{{ number(summary?.receipt_progress) }}%</strong><ElProgress :percentage="progress" :show-text="false" :stroke-width="6" /></div>
        <div v-if="!warehouse && !cutting"><span>喷塑总面积</span><strong>{{ formatOutsourcingMoney(order.total_area_sqm, '—') }} ㎡</strong></div>
        <div v-if="!warehouse"><span>计划加工金额</span><strong>{{ formatOutsourcingMoney(order.planned_amount) }} 元</strong></div>
      </div>
    </section>
    <section v-if="!warehouse && internalParts?.length" class="panel">
      <div class="section-heading"><h2>本厂车缝部位</h2><span class="muted">本厂计入计划金额，单独核算</span></div>
      <TubeOutsourcingDetailTable class="plan-parts-table" :columns="columns" :rows="internalParts" row-key="component_identity">
        <template #cell-expected_return_date="{ row }">{{ row.expected_return_date || order.expected_return_date }}</template>
        <template #cell-part_name="{ row }"><ProcessingMaterialDetails :materials="row">{{ row.part_name }}</ProcessingMaterialDetails></template>
        <template v-for="column in componentSourceColumns" :key="column.key" #[`cell-${column.key}`]="{ row }"><FabricPlanColors v-if="column.sourceField === 'color' && row.colors" :colors="row.colors" :label="row.part_name" :unit="row.unit || order.output_unit || ''" /><ComponentSourceMaterials v-else :sources="row.component_source_materials" :field="column.sourceField" /></template>
        <template #cell-planned_amount="{ row }">{{ formatOutsourcingMoney(row.planned_amount, '—') }}</template>
        <template #cell-specification="{ row }">{{ row.specification || '—' }}</template>
        <template #cell-unit_price="{ row }">{{ formatOutsourcingMoney(row.unit_price) }} 元/{{ row.unit }}</template>
      </TubeOutsourcingDetailTable>
    </section>
    <section v-if="showExternalParts || order.planned_materials?.length || order.remark" class="panel"><template v-if="showExternalParts"><div class="section-heading"><h2>{{ printPieces ? '丝印裁片' : order.sewing_inputs ? '委外部位' : '委外部件' }}</h2><span class="muted">按 BOM 数量计算进度，实际数量如实累计</span></div><TubeOutsourcingDetailTable class="plan-parts-table" :columns="columns" :rows="detailLines"><template #cell-expected_return_date="{ row }">{{ row.expected_return_date || order.expected_return_date }}</template><template #cell-purchase_reference="{ row }"><span :title="row.purchase_reference?.conversion_note">{{ quantityReferenceKnown(row) ? number(row.purchase_reference?.quantity) : '—' }}</span></template><template v-for="column in componentSourceColumns" :key="column.key" #[`cell-${column.key}`]="{ row }"><FabricPlanColors v-if="column.sourceField === 'color' && row.colors" :colors="row.colors" :label="row.part_name" :unit="row.unit || order.output_unit || ''" /><ComponentSourceMaterials v-else :sources="row.component_source_materials" :field="column.sourceField" /></template><template #cell-part_name="{ row }"><ProcessingMaterialDetails :materials="row" :alternatives="row.sources">{{ row.part_name }}</ProcessingMaterialDetails></template><template #cell-shape="{ row }">{{ powderDetailAttribute(row, 'shape') }}</template><template #cell-thickness="{ row }">{{ powderDetailAttribute(row, 'thickness') }}</template><template #cell-spray_color="{ row }">{{ powderDetailAttribute(row, 'spray_color') }}</template><template #cell-unit_area_sqm="{ row }">{{ powderDetailAttribute(row, 'unit_area_sqm') }}</template><template #cell-line_area_sqm="{ row }">{{ formatOutsourcingMoney(row.line_area_sqm, '—') }}</template><template #cell-price_unit="{ row }">{{ row.price_unit === 'SQUARE_METER' ? '按㎡' : '按支' }}</template><template #cell-unit_price="{ row }">{{ formatOutsourcingMoney(row.unit_price) }}<template v-if="partFlow"> 元/{{ row.unit }}</template><template v-else-if="!cutting"> 元/{{ row.price_unit === 'SQUARE_METER' ? '㎡' : '支' }}</template></template><template #cell-planned_amount="{ row }">{{ formatOutsourcingMoney(row.planned_amount) }}</template><template #cell-received_amount="{ row }">{{ formatOutsourcingMoney(row.received_amount) }}<small v-if="row.has_unknown_receipt_amount"> + 未知</small></template></TubeOutsourcingDetailTable></template><div v-if="partFlow && order.planned_materials?.length" class="planned-materials"><h3>计划附带辅料</h3><div class="tube-detail-table-wrap"><table class="tube-detail-table planned-material-table"><thead><tr><th>辅料</th><th>规格</th><th>材质</th><th>颜色</th><th>数量</th><th>单位</th><th>加工厂</th></tr></thead><tbody><tr v-for="material in order.planned_materials" :key="`${material.bom_line_id}:${material.factory_id}`"><td><ProcessingMaterialDetails :materials="{ input_material_selection_snapshot: material.material_selection_snapshot }">{{ material.name }}</ProcessingMaterialDetails></td><td>{{ plannedMaterialSpecification(material) }}</td><td>{{ material.material || material.material_selection_snapshot?.attributes?.material || '—' }}</td><td>{{ material.color || material.material_selection_snapshot?.attributes?.color || '—' }}</td><td class="num">{{ number(material.quantity) }}</td><td>{{ material.unit }}</td><td>{{ material.factory_name || '—' }}</td></tr></tbody></table></div><p class="muted">每次实际发货时填写本次数量。</p></div><p v-else-if="cutting && order.planned_materials?.length" class="muted">计划附带辅料：<template v-for="(material, index) in order.planned_materials" :key="material.bom_line_id">{{ index ? '、' : '' }}<ProcessingMaterialDetails :materials="{ input_material_selection_snapshot: material.material_selection_snapshot }">{{ material.name }}</ProcessingMaterialDetails> {{ number(material.quantity) }} {{ material.unit }}</template>；每次实际发货时填写本次数量。</p><p class="muted">{{ order.remark || '无备注' }}</p></section>
    <section v-if="order.sewing_inputs && inputParts.length" class="panel"><h2>裁片投入</h2><p class="muted">目标数量按各部位的裁片用量计算，累计已发数量只统计委外发出的裁片。</p><div class="tube-detail-table-wrap"><table class="tube-detail-table plan-input-table"><thead><tr><th>部位</th><th>裁片</th><th>规格</th><th v-for="column in componentSourceColumns" :key="column.key" :style="{ width: `${column.width}px` }">{{ column.label }}</th><th>单位</th><th>每部位数量</th><th>目标对应数量</th><th>累计已发数量</th></tr></thead><tbody><tr v-for="piece in inputParts" :key="piece.component_identity"><td>{{ piece.parent_name }}</td><td><ProcessingMaterialDetails :materials="piece">{{ piece.part_name }}</ProcessingMaterialDetails></td><td>{{ piece.specification || '—' }}</td><td v-for="column in componentSourceColumns" :key="column.key"><FabricPlanColors v-if="column.sourceField === 'color' && piece.colors" :colors="piece.colors" :label="piece.part_name" :unit="piece.unit" /><ComponentSourceMaterials v-else :sources="piece.component_source_materials" :field="column.sourceField" /></td><td>{{ piece.unit }}</td><td>{{ number(piece.pieces_per_part) }}</td><td>{{ number(piece.target_quantity) }}</td><td>{{ number(piece.dispatched_quantity) }}</td></tr></tbody></table></div></section>
    <TubeOutsourcingPlanRecords v-if="!groupMember" ref="records" :order="order" :warehouse="warehouse" :print-tracking="readOnly" :blocked="Boolean(blocked || identityBlocked || mode || quantityEditing)"
      :busy="saving || checkingPending" :pending="pending?.kind === 'CORRECTION'" :write-blocked="Boolean(storageError || loading || (pending && pending.kind !== 'CORRECTION'))"
      :request-conflict="pending?.kind === 'CORRECTION' && pending.request_conflict"
      :message="correctionActive || pending?.kind === 'CORRECTION' ? message : ''" :refresh-required="correctionRefreshRequired"
      @active="correctionActive = $event" @prepared="preparedCorrection" @correct="submitCorrection" @check="checkCorrection" @retry="postPending">
      <template #dispatch-action><ElButton v-if="warehouse" type="primary" :disabled="!canDispatch" @click="open('DISPATCH')">材料发出</ElButton></template>
      <template #receipt-action><ElButton v-if="warehouse" type="primary" :disabled="!canReceive" @click="open('RECEIPT')">外发入库</ElButton></template>
    </TubeOutsourcingPlanRecords>
    <template v-if="pending"><ElButton type="primary" :loading="saving || checkingPending" :disabled="storageError || identityBlocked || blocked || loading || checkingPending" @click="pending.kind === 'CORRECTION' ? checkCorrection() : postPending()">核对本次提交</ElButton><ElButton v-if="pending.kind === 'CORRECTION' && !pending.request_conflict" :disabled="saving || checkingPending || storageError || identityBlocked || blocked" @click="postPending">按原请求重试</ElButton></template>
  </div>
  <AppWindowDialog v-if="!actionOnly" :model-value="quantityEditing" :title="partFlow ? '编辑计划数量与单价' : '编辑计划数量'" :width="1500" class="tube-outsourcing-detail-dialog" :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving" @update:model-value="closeQuantityEditor">
    <SewingProductSelect v-if="editableMembers?.length" :model-value="editProduct" :products="editableMembers.map(m => ({id: m.id, label: printMemberNames.get(m.id) || m.color}))"
      label="编辑产品颜色" :disabled="loading || saving" @update:model-value="selectEditProduct" />
    <ElAlert v-if="quantityError" :title="quantityError" type="warning" :closable="false" />
    <p class="muted">{{ partFlow ? '按各部位单位填写目标和单价；对应投入数量不能少于累计已发。修改单价仅用于后续回货，历史回货保持原价，原空价保持未知。' : '计划数量按委外需求填写，采购入库数量仅供参考；修改后的计划数量不能小于累计已发。' }}</p>
    <TubeOutsourcingDetailTable v-loading="loading" class="plan-quantity-table" :columns="quantityColumns" :rows="quantityOrder?.lines || []">
      <template v-for="column in componentSourceColumns" :key="column.key" #[`cell-${column.key}`]="{ row }"><ComponentSourceMaterials :sources="row.component_source_materials" :field="column.sourceField" /></template><template #cell-part_name="{ row }"><ProcessingMaterialDetails :materials="row">{{ row.part_name }}</ProcessingMaterialDetails></template>
      <template #cell-shape="{ row }">{{ tubeMaterialColumn(row, 'shape') }}</template>
      <template #cell-thickness="{ row }">{{ tubeMaterialColumn(row, 'thickness') }}</template>
      <template #cell-spray_color="{ row }">{{ tubeMaterialColumn(row, 'spray_color') }}</template>
      <template #cell-purchase_reference="{ row }"><span :title="row.purchase_reference?.conversion_note">{{ quantityReferenceKnown(row) ? number(row.purchase_reference?.quantity) : '—' }}</span></template>
      <template #cell-dispatched_quantity="{ row }">{{ number(row.dispatched_quantity ?? '0') }}</template>
      <template #cell-unit_price="{ row }"><ElInput v-model="priceValues[row.id]" :disabled="quantityLocked" inputmode="decimal" placeholder="历史空价可补填" :aria-label="`${row.part_name}加工单价`"><template #suffix>元/{{ row.unit }}</template></ElInput></template>
      <template #cell-quantity="{ row }"><ElInput v-model="quantityValues[row.id]" :disabled="quantityLocked" inputmode="numeric" :aria-label="`${row.part_name}计划数量`" /></template>
    </TubeOutsourcingDetailTable>
    <template #footer><ElButton :disabled="saving" @click="closeQuantityEditor">关闭</ElButton><ElButton v-if="quantityError || quantityRefreshRequired" :disabled="loading || saving || identityBlocked || blocked" @click="loadQuantityEditor">重新加载</ElButton><ElButton type="primary" :disabled="quantityLocked" :loading="saving" @click="saveQuantity">{{ partFlow ? '保存数量与单价' : '保存数量' }}</ElButton></template>
  </AppWindowDialog>
  <tbody v-if="printEntryLabel" v-show="!entryHidden" ref="entryTable" class="group-print-rows" :inert="entryHidden || undefined" :aria-label="printEntryLabel">
    <tr v-if="loading || storageError || identityBlocked || message || !mode"><td>{{ printEntryLabel }}</td><td :colspan="requestedMode === 'DISPATCH' ? 10 : 8" role="status">{{ message || (loading ? '正在读取裁片…' : storageError ? storageReason : actionUnavailable) }}</td></tr>
    <tr v-for="row in entryRows" :key="row.id">
      <MergedCell :span="printSpans.get(row.id)?.product">{{ printEntryLabel }}</MergedCell><MergedCell :span="printSpans.get(row.id)?.parent">{{ printParent(row) }}</MergedCell><td><ProcessingMaterialDetails :materials="entryMaterial(row)">{{ row.name }}</ProcessingMaterialDetails></td>
      <MergedCell :span="printSpans.get(row.id)?.specification">{{ entryAttribute(row, 'specification') }}</MergedCell><MergedCell :span="printSpans.get(row.id)?.factory">{{ entryFactory(row.id) }}</MergedCell>
      <td v-if="mode === 'DISPATCH'" class="num">{{ number(planned(row.id)) }} {{ entryUnit(row.id) }}</td>
      <td class="num">{{ number(mode === 'DISPATCH' ? sent(row.id) : received(row.id)) }} {{ entryUnit(row.id) }}</td>
      <td v-if="mode === 'DISPATCH'" class="num">{{ number(dispatchRemaining(row.id)) }} {{ entryUnit(row.id) }}</td>
      <td class="num">{{ number(mode === 'DISPATCH' ? entryAvailable(row) : processorRemaining(row.id)) }} {{ entryUnit(row.id) }}
        <div v-if="mode === 'DISPATCH' && dispatchRemaining(row.id) > 0 && printingStockZones.get(row.component)?.length" class="printed-stock">
          <ElButton v-for="stock in printingStockZones.get(row.component)" :key="stock.zone_id" link type="primary" :disabled="locked" @click="useCutPieceStock(row, stock.zone_id)">从{{ zoneName(stock.zone_id) }}发（{{ number(Math.min(dispatchRemaining(row.id), Number(stock.available_quantity))) }} {{ entryUnit(row.id) }}）</ElButton>
        </div>
      </td>
      <td class="num" :data-remaining="hasRemaining(row.id) || undefined"><ElInput v-model="row.quantity" :disabled="locked || !mode" inputmode="numeric" placeholder="0或空白" :aria-label="printEntryLabel + ' ' + row.name + '本次数量'" /></td>
      <td v-if="mode === 'RECEIPT'"><ElSelect v-model="row.zone" :disabled="locked || !(Number(row.quantity) > 0)" :aria-label="printEntryLabel + ' ' + row.name + '入库库区'"><ElOption v-for="item in receiptZones" :key="item.id" :label="item.name" :value="item.id" /></ElSelect></td>
      <td v-else-if="perLineSources"><ElSelect :model-value="row.sourceKey" :options="rowSources" :props="{ value: 'key' }" :disabled="locked" :aria-label="printEntryLabel + ' ' + row.name + '发料来源'" filterable clearable placeholder="选择来源或库区" @change="changeRowSource(row, $event)" /></td>
      <td v-else><ElSelect :model-value="source" :disabled="locked" :aria-label="printEntryLabel + '发料来源'" @change="changeSource"><ElOption v-for="item in dispatchSources" :key="item.value" :value="item.value" :label="item.label" /></ElSelect>
        <ElSelect v-if="!direct" v-model="zone" :disabled="locked" :aria-label="printEntryLabel + '来源库区'" @change="loadSource"><ElOption v-for="item in sourceZones" :key="item.id" :value="item.id" :label="item.name" /></ElSelect>
      </td>
    </tr>
  </tbody>
  <component v-else :is="groupEntry ? EmbeddedEntry : AppWindowDialog" :model-value="actionOnly || Boolean(mode)" :title="pending?.kind === 'CORRECTION' ? '收发记录更正核对' : dialogMode === 'DISPATCH' ? '材料发出' : '外发入库'" :fullscreen="pending?.kind !== 'CORRECTION'" :width="1800" class="tube-outsourcing-detail-dialog plan-action-dialog" :close-on-click-modal="!saving" :close-on-press-escape="!saving" :show-close="!saving" @update:model-value="close"
    @opened="!groupEntry && (order.sewing_inputs || printPieces) && mode && focusEntryQuantity()"
    @keydown.down.enter="mode === 'DISPATCH' && focusTableInputBelow($event, 'table input[inputmode]')">
    <p v-if="!groupEntry"><template v-if="dialogMode === 'RECEIPT'"><strong>生产任务单号 {{ order.task_number || '—' }}</strong> · </template><template v-else-if="tubeDispatch"><strong>生产任务单号 {{ order.task_order_number || order.task_number }}</strong> · </template>{{ order.order_number }} · {{ order.product_name }} · {{ order.craft_name }}</p>
    <ElAlert v-if="identityBlocked" title="身份尚未核验或已变化，已暂停本页操作。请核验身份后重新打开本页。" type="warning" :closable="false" />
    <ElAlert v-if="storageError" :title="storageReason" type="warning" :closable="false" />
    <ElAlert v-if="blocked" title="正在核对委外总单，请稍候。" type="info" :closable="false" />
    <ElAlert v-if="message && !quantityIssueRow" :title="message" type="warning" :closable="false" />
    <p v-if="pending?.kind === 'CORRECTION'">待核对：{{ pending.payload.record_kind === 'DISPATCH' ? '外发' : '入库' }}记录{{ pending.payload.operation === 'DELETE' ? '整次删除' : '调整' }}。请先核对原请求，再办理新的收发。</p>
    <div v-if="!mode" class="plan-action-status"><p>{{ actionUnavailable }}</p></div>
    <template v-else>
      <div v-if="!groupEntry || (mode === 'DISPATCH' && !perLineSources)" class="plan-fields">
        <label v-if="!groupEntry" class="form-field"><span>{{ mode === 'DISPATCH' ? '实际发出日期' : '入库日期' }}</span><ElDatePicker v-model="date" type="date" value-format="YYYY-MM-DD" :disabled="locked" :aria-label="mode === 'DISPATCH' ? '实际发出日期' : '入库日期'" /></label>
        <template v-if="mode === 'DISPATCH' && !perLineSources">
          <div v-if="tubeDispatch" class="form-field">
            <span>实际材料来源</span>
            <div class="plan-dispatch-source">
              <strong>{{ dispatchSourceLabels[source] || order.source_label }}</strong>
              <ElDropdown v-if="dispatchSources.length > 1" trigger="click" placement="bottom-start" :disabled="locked" @command="changeSource">
                <ElButton link type="primary" :disabled="locked">更换来源</ElButton>
                <template #dropdown>
                  <ElDropdownMenu>
                    <ElDropdownItem v-for="item in dispatchSources" :key="item.value" :command="item.value" :disabled="item.value === source">{{ dispatchSourceLabels[item.value] || item.label }}</ElDropdownItem>
                  </ElDropdownMenu>
                </template>
              </ElDropdown>
            </div>
          </div>
          <label v-else-if="!splitPrinted || entryRows.length" class="form-field"><span>{{ splitPrinted ? '普通裁片来源' : '实际材料来源' }}</span><ElSelect :model-value="source" :disabled="locked" :aria-label="splitPrinted ? '普通裁片来源' : '实际材料来源'" @change="changeSource"><ElOption v-for="item in dispatchSources" :key="item.value" :value="item.value" :label="item.label" /></ElSelect></label>
          <label v-if="processorDispatch" class="form-field"><span>来源丝印厂</span><ElSelect v-model="sourceFactory" :disabled="locked" aria-label="来源丝印厂" placeholder="选择来源丝印厂" no-data-text="暂无待交裁片"><ElOption v-for="[id, name] in processorFactories" :key="id" :value="id" :label="name" /></ElSelect></label>
          <label v-if="!direct && (!splitPrinted || entryRows.length)" class="form-field"><span>实际来源库区</span><ElSelect v-model="zone" :disabled="locked" aria-label="实际来源库区" :placeholder="tubeDispatch ? '请选择实际取货库区' : undefined" @change="loadSource"><ElOption v-for="item in sourceZones" :key="item.id" :value="item.id" :label="`${item.warehouse_name} / ${item.name}`" /></ElSelect></label>
        </template>
        <label v-else-if="!groupEntry && mode === 'RECEIPT'" class="form-field"><span>入库仓库</span><ElSelect :model-value="warehouseId" :disabled="locked" aria-label="入库仓库" @update:model-value="changeReceiptWarehouse"><ElOption v-for="item in receiptPreview?.warehouses || []" :key="item.id" :value="item.id" :label="item.name" /></ElSelect></label>
        <label v-if="!groupEntry && sewingReceipt" class="form-field"><span>入库库区</span>
          <ElSelect v-model="sewingZone" :disabled="locked || !warehouseId" aria-label="入库库区" placeholder="请选择库区">
            <ElOption v-for="item in receiptZones" :key="item.id" :value="item.id" :label="item.name" />
          </ElSelect>
        </label>
      </div>
      <h3 v-if="splitPrinted && entryRows.length">普通裁片</h3>
      <div v-if="partFlow && (!splitPrinted || entryRows.length)" v-loading="loading" class="tube-detail-table-wrap"><table ref="entryTable" class="tube-detail-table plan-entry-table plan-entry-table--parts" :class="{ 'sewing-dispatch-table': inputMode }" @keydown.down.enter="!groupEntry && mode === 'RECEIPT' && focusTableInputBelow($event)">
        <thead><tr><th v-if="printPieces">所属部位</th><th>{{ inputMode || printPieces ? '裁片' : '部位' }}</th><th>规格</th><th v-for="column in componentSourceColumns" :key="column.key" :style="{ width: `${column.width}px` }">{{ column.label }}</th><th v-if="!inputMode">单位</th><th v-if="processorDispatch">来源丝印单</th><th v-if="processorDispatch" class="num">丝印厂待交</th>
          <th v-if="showPieceDispatchDemand" class="num">需要外发</th><th v-if="mode === 'DISPATCH'" class="num">可外发多少</th>
          <th v-if="showReceiptDemand" class="num">订单需求量</th><th v-if="mode === 'DISPATCH'" class="num">已外发</th><th v-else class="num">累计入库</th>
          <th v-if="showPieceDispatchDemand" class="num">剩余待发</th><th v-if="printPieces && mode === 'RECEIPT'" class="num">丝印厂待交</th><th class="num">本次数量</th><th>{{ processorDispatch ? '目的车缝厂' : '加工厂' }}</th><th v-if="perLineSources" class="source-column">来源 / 库区</th><th v-else-if="rowReceiptZone">入库库区</th></tr></thead>
        <tbody><tr v-for="row in entryRows" :key="row.id"><MergedCell v-if="printPieces" :span="partSpans.get(row.id)?.parent">{{ printParent(row) }}</MergedCell><td :title="inputMode ? row.name : undefined"><ProcessingMaterialDetails :materials="entryMaterial(row)">{{ row.name }}</ProcessingMaterialDetails>
          <div v-if="!processorDispatch && printedPiece(row.component)" class="printed-stock">
            <span>回仓已丝印可用 {{ number(printedPiece(row.component)?.printed_available_quantity) }} {{ entryUnit(row.id) }}</span>
            <template v-if="source === 'CUTTING'"><ElButton v-for="stock in printedPiece(row.component)?.stock_zones" :key="stock.zone_id" link type="primary" :disabled="locked" @click="useCutPieceStock(row, stock.zone_id)">从{{ zoneName(stock.zone_id) }}发（{{ dispatchAmount(stock.available_quantity, entryUnit(row.id)) }}）</ElButton></template>
          </div>
        </td><MergedCell :span="partSpans.get(row.id)?.specification">{{ entryAttribute(row, 'specification') }}</MergedCell><MergedCell v-for="column in componentSourceColumns" :key="column.key" :span="partSpans.get(row.id)?.[column.key]"><ComponentSourceMaterials :sources="entryMaterial(row).component_source_materials" :field="column.sourceField" /></MergedCell><td v-if="!inputMode">{{ entryUnit(row.id) }}</td>
          <template v-if="processorDispatch"><td>{{ processorSources.get(row.component)?.order_number }}</td><td class="num">{{ dispatchAmount(processorSources.get(row.component)?.available_quantity, entryUnit(row.id)) }}</td></template>
          <td v-if="showPieceDispatchDemand" class="num">{{ dispatchAmount(planned(row.id), entryUnit(row.id)) }}</td>
          <td v-if="showReceiptDemand" class="num">{{ number(receiptDemand(row.id)) }}</td>
          <template v-if="mode === 'DISPATCH'"><td class="num">
            {{ dispatchAmount(entryAvailable(row), entryUnit(row.id)) }}
            <div v-if="dispatchRemaining(row.id) > 0 && printingStockZones.get(row.component)?.length" class="printed-stock print-stock-options">
              <small>裁片库存可发</small>
              <ElButton v-for="stock in printingStockZones.get(row.component)" :key="stock.zone_id" link type="primary"
                :disabled="locked" @click="useCutPieceStock(row, stock.zone_id)">从{{ zoneName(stock.zone_id) }}发（{{ number(Math.min(dispatchRemaining(row.id), Number(stock.available_quantity))) }} {{ entryUnit(row.id) }}）</ElButton>
            </div>
          </td><td class="num">{{ dispatchAmount(sent(row.id), entryUnit(row.id)) }}</td></template><td v-else class="num">{{ number(received(row.id)) }}</td>
          <td v-if="showPieceDispatchDemand" class="num">{{ dispatchAmount(dispatchRemaining(row.id), entryUnit(row.id)) }}</td>
          <td v-if="printPieces && mode === 'RECEIPT'" class="num">{{ number(processorRemaining(row.id)) }}</td>
          <td class="num" :data-quantity-issue="quantityIssueRow === row.id || undefined" :data-remaining="hasRemaining(row.id) || undefined">
            <ReceiptQuantityInput v-if="inputMode" v-model="row.quantity" :disabled="locked" inputmode="numeric" placeholder="0或空白"
              :aria-label="`${row.fieldLabel}本次数量`" :error="sewingQuantityHint(row)" @input="clearQuantityIssue" />
            <ElInput v-else v-model="row.quantity" :disabled="locked" inputmode="numeric" placeholder="0或空白" :aria-label="`${row.name}本次数量`" />
          </td>
          <MergedCell :span="partSpans.get(row.id)?.factory">{{ entryFactory(row.id) }}</MergedCell>
          <td v-if="perLineSources" class="plan-row-source">
            <ElSelect :model-value="row.sourceKey" :disabled="locked" :aria-label="`${row.fieldLabel ?? row.name}发料来源`" placeholder="选择来源或库区"
              :options="rowSources" :props="{ value: 'key' }" filterable clearable @change="changeRowSource(row, $event)" />
          </td>
          <td v-else-if="rowReceiptZone"><ElSelect v-model="row.zone" :disabled="locked || !(Number(row.quantity) > 0)" :aria-label="`${row.name}入库库区`"><ElOption v-for="item in receiptZones" :key="item.id" :value="item.id" :label="item.name" /></ElSelect></td>
        </tr><tr v-if="processorDispatch && !entryRows.length"><td colspan="16">{{ processorFactories.length ? '请选择来源丝印厂查看待交裁片。' : '当前订单没有可从丝印厂直送的裁片。' }}</td></tr></tbody>
      </table></div>
      <div v-else-if="!partFlow" v-loading="loading" class="tube-detail-table-wrap"><table ref="entryTable" @keydown.down.enter="mode === 'RECEIPT' && focusTableInputBelow($event)" class="tube-detail-table plan-entry-table" :class="{ 'plan-entry-table--tube': !cutting }">
        <colgroup>
          <col style="width:90px" /><col style="width:70px" /><col style="width:110px" /><template v-if="cutting"><col style="width:80px" /><col style="width:75px" /></template><template v-else><col style="width:60px" /><col style="width:65px" /><col style="width:75px" /><col style="width:75px" /></template><col v-if="mode === 'DISPATCH'" style="width:90px" /><col style="width:80px" /><col style="width:80px" />
          <col v-if="tubeDispatch" style="width:110px" /><col v-if="warehouseDispatch || perLineSources" style="width:110px" />
          <col style="width:105px" /><col style="width:110px" /><col v-if="perLineSources" style="width:220px" /><col v-else-if="rowReceiptZone" style="width:130px" />
        </colgroup>
        <thead><tr>
          <th>部位</th><th>材质</th><th>规格</th><template v-if="cutting"><th>颜色</th><th class="num">每套片数</th></template><template v-else><th>形状</th><th>厚度 mm</th><th>喷塑颜色</th><th>切割长度 mm</th></template><th v-if="mode === 'DISPATCH'" class="num">需要外发（{{ unit }}）</th><th class="num">累计已发</th><th v-if="showReceiptDemand" class="num">订单需求量</th><th class="num">累计入库</th>
          <th v-if="tubeDispatch" class="num">本单剩余可发（支）</th><th v-if="perLineSources" class="num">库区可用（{{ unit }}）</th><th v-else-if="warehouseDispatch" class="num">当前库区可用（支）</th>
          <th class="num">本次{{ mode === 'DISPATCH' ? '外发' : '入库' }}（{{ unit }}）</th><th>{{ mode === 'RECEIPT' ? '计划加工厂' : '加工厂' }}</th><th v-if="perLineSources">来源 / 库区</th><th v-else-if="rowReceiptZone">入库库区</th>
        </tr></thead>
        <tbody><tr v-for="row in entries" :key="row.id">
          <td><ProcessingMaterialDetails :materials="mode === 'DISPATCH' ? entryMaterial(row) : { output_material_selection_snapshot: order.lines.find(item => item.id === row.id)?.output_material_selection_snapshot }">{{ row.name }}</ProcessingMaterialDetails></td>
          <MergedCell :span="entrySpans.get(row.id)?.material">{{ entryAttribute(row, 'material') }}</MergedCell><MergedCell :span="entrySpans.get(row.id)?.specification">{{ entryAttribute(row, 'specification') }}</MergedCell>
          <template v-if="cutting"><MergedCell :span="entrySpans.get(row.id)?.color">{{ entryAttribute(row, 'fabric_color') }}</MergedCell><td class="num">{{ number(entryMaterial(row).pieces_per_set) }}</td></template><template v-else><MergedCell :span="entrySpans.get(row.id)?.shape">{{ tubeMaterialColumn(entryMaterial(row), 'shape') }}</MergedCell><td>{{ tubeMaterialColumn(entryMaterial(row), 'thickness') }}</td><MergedCell :span="entrySpans.get(row.id)?.color">{{ tubeMaterialColumn(entryMaterial(row), 'spray_color') }}</MergedCell><td>{{ entryAttribute(row, 'cutting_length_mm') }}</td></template>
          <td v-if="mode === 'DISPATCH'" class="num">{{ number(planned(row.id)) }}</td><td class="num">{{ number(sent(row.id)) }}</td><td v-if="showReceiptDemand" class="num">{{ number(receiptDemand(row.id)) }}</td><td class="num">{{ number(received(row.id)) }}</td>
          <td v-if="tubeDispatch" class="num">{{ number(dispatchRemaining(row.id)) }}
            <div v-if="metalLimits.get(row.id)?.hint" class="muted">{{ metalLimits.get(row.id)?.hint }}</div>
          </td>
          <td v-if="warehouseDispatch || perLineSources" class="num">{{ number(dispatchStockQuantity(row)) }}</td>
          <td class="num" :data-quantity-issue="quantityIssueRow === row.id || undefined">
            <ElInput v-model="row.quantity" :disabled="locked" inputmode="numeric" placeholder="0或空白" :aria-label="`${row.name}本次数量`" :aria-invalid="quantityIssueRow === row.id || undefined" :aria-describedby="quantityIssueRow === row.id ? `dispatch-quantity-issue-${row.id}` : undefined" @input="clearQuantityIssue" />
            <p v-if="message && quantityIssueRow === row.id" :id="`dispatch-quantity-issue-${row.id}`" class="plan-quantity-issue" role="alert">{{ message }}</p>
          </td>
          <MergedCell :span="entrySpans.get(row.id)?.factory">{{ entryFactory(row.id) }}</MergedCell>
          <td v-if="perLineSources" class="plan-row-source">
            <ElSelect :model-value="row.sourceKey" :disabled="locked" :aria-label="`${row.name}发料来源`" placeholder="选择来源或库区"
              :options="rowSources" :props="{ value: 'key' }" filterable clearable @change="changeRowSource(row, $event)" />
          </td>
          <td v-else-if="rowReceiptZone"><ElSelect v-model="row.zone" :disabled="locked || !(Number(row.quantity) > 0)" :aria-label="`${row.name}入库库区`"><ElOption v-for="item in receiptZones" :key="item.id" :value="item.id" :label="item.name" /></ElSelect></td>
        </tr></tbody>
      </table></div>
      <section v-if="printedRows.length" class="sewing-print-dispatch">
        <h3>丝印裁片</h3>
        <div class="tube-detail-table-wrap">
          <table ref="printedTable" class="tube-detail-table plan-entry-table plan-entry-table--parts sewing-dispatch-table sewing-print-table">
            <thead><tr>
              <th>裁片</th><th>规格</th>
              <th v-for="column in componentSourceColumns" :key="column.key" :style="{ width: column.width + 'px' }">{{ column.label }}</th>
              <th class="num">需要外发</th><th class="num">已外发</th><th class="num">剩余待发</th><th class="source-column">来源</th><th class="num">可发数量</th><th class="num">本次数量</th><th>目的车缝厂</th>
            </tr></thead>
            <tbody>
              <template v-for="{ row, warehouses, processor } in printedRows" :key="row.id">
                <tr v-for="(stock, index) in warehouses" :key="stock.zone_id" data-print-source="warehouse">
                  <template v-if="index === 0">
                    <td :rowspan="warehouses.length + 1" :title="row.name"><ProcessingMaterialDetails :materials="entryMaterial(row)">{{ row.name }}</ProcessingMaterialDetails></td>
                    <td :rowspan="warehouses.length + 1">{{ entryAttribute(row, 'specification') }}</td>
                    <td v-for="column in componentSourceColumns" :key="column.key" :rowspan="warehouses.length + 1"><ComponentSourceMaterials :sources="entryMaterial(row).component_source_materials" :field="column.sourceField" /></td>
                    <td :rowspan="warehouses.length + 1" class="num">{{ dispatchAmount(planned(row.id), entryUnit(row.id)) }}</td>
                    <td :rowspan="warehouses.length + 1" class="num">{{ dispatchAmount(sent(row.id), entryUnit(row.id)) }}</td>
                    <td :rowspan="warehouses.length + 1" class="num">{{ dispatchAmount(dispatchRemaining(row.id), entryUnit(row.id)) }}</td>
                  </template>
                  <td class="sewing-print-zone">{{ zoneName(stock.zone_id) || '—' }}</td>
                  <td class="num">{{ number(stock.available_quantity) }} {{ entryUnit(row.id) }}</td>
                  <td class="num" :data-quantity-issue="quantityIssueRow === row.id + ':' + stock.zone_id || undefined">
                    <ReceiptQuantityInput v-model="row.printedStock[stock.zone_id]" inputmode="numeric" placeholder="0或空白"
                    :error="quantityIssueRow === row.id + ':' + stock.zone_id ? message : ''" @input="clearQuantityIssue"
                    :disabled="locked || !stock.zone_id || !dispatchRemaining(row.id)"
                    :aria-label="`${row.fieldLabel}本次从入库发 ${zoneName(stock.zone_id)}`" /></td>
                  <td v-if="index === 0" :rowspan="warehouses.length + 1">{{ entryFactory(row.id) }}</td>
                </tr>
                <tr data-print-source="processor">
                  <td class="sewing-print-zone" :title="processor?.order_number">
                    {{ processor?.factory_name ? `加工点：${processor.factory_name}` : '—' }}
                  </td>
                  <td class="num">{{ number(processor?.available_quantity ?? 0) }} {{ entryUnit(row.id) }}</td>
                  <td class="num" :data-quantity-issue="quantityIssueRow === row.id || undefined">
                    <ReceiptQuantityInput v-model="row.printedProcessor" inputmode="numeric" placeholder="0或空白"
                    :error="quantityIssueRow === row.id ? message : ''" @input="clearQuantityIssue"
                    :disabled="locked || !Number(processor?.available_quantity) || !dispatchRemaining(row.id)"
                    :aria-label="row.fieldLabel + '本次从加工点发'" /></td>
                </tr>
              </template>
            </tbody>
          </table>
        </div>
      </section>
      <p v-if="!perLineSources" class="muted">{{ splitPrinted ? '入库发出与加工点发出合计不能超过本行剩余待发量。' : processorDispatch ? '按丝印厂直接交给目的车缝厂的实际数量登记。' : printPieces && mode === 'RECEIPT' ? '本次收回的裁片将标记为「已丝印」。' : printPieces && mode === 'DISPATCH' ? '可外发数量取当前来源可用量和本单剩余待发量中的较小值。' : mode === 'DISPATCH' ? '可外发多少 = 总单目标数量 - 已外发数量；本次外发不能超过可外发数量，库存来源还需满足实际库存。' : '按实际回货数量填写本次收到的部件，其余留空或填0。加工厂按总单计划显示，回货不匹配外发批次。' }}</p>
      <template v-if="!groupEntry && mode === 'DISPATCH' && cutting && materialEntries.length"><h3>本次附带辅料（选填）</h3><div class="tube-detail-table-wrap"><table ref="materialTable" class="tube-detail-table plan-entry-table plan-material-table" :class="{ 'plan-material-table--parts': partFlow }"><thead><tr><th>辅料</th><template v-if="partFlow"><th>规格</th><th>材质</th><th>颜色</th><th v-if="!inputMode">单位</th></template><th class="num">可外发多少</th><th class="num">已外发</th><th class="num">本次数量</th><th>加工厂</th><th>来源库区</th></tr></thead><tbody><tr v-for="row in materialEntries" :key="row.id">
        <td><ProcessingMaterialDetails :materials="{ input_material_selection_snapshot: materialSource(row.id)?.material_selection_snapshot }">{{ row.name }}</ProcessingMaterialDetails><span v-if="row.externalSupply">（外供）</span></td><template v-if="partFlow"><MergedCell :span="materialSpans.get(row.id)?.specification">{{ materialSpecificationValue(materialSource(row.id) || {}) }}</MergedCell><MergedCell :span="materialSpans.get(row.id)?.material">{{ materialSource(row.id)?.material || '—' }}</MergedCell><MergedCell :span="materialSpans.get(row.id)?.color">{{ materialSource(row.id)?.color || '—' }}</MergedCell><td v-if="!inputMode">{{ materialSource(row.id)?.unit || '—' }}</td></template>
        <td v-if="row.externalSupply" colspan="5" class="num">—</td>
        <template v-else>
        <td class="num">{{ dispatchAmount(materialSource(row.id)?.max_quantity ?? '0', materialSource(row.id)?.unit || '') }}</td><td class="num">{{ dispatchAmount(materialSource(row.id)?.outsourcing_issued_quantity ?? '0', materialSource(row.id)?.unit || '') }}</td>
        <td class="num" :data-quantity-issue="quantityIssueRow === row.id || undefined">
          <ReceiptQuantityInput v-if="inputMode" v-model="row.quantity" :disabled="locked" inputmode="decimal" :aria-label="`${row.name}本次辅料数量`"
            :error="quantityIssueRow === row.id ? message : ''" @input="clearQuantityIssue" />
          <ElInput v-else v-model="row.quantity" :disabled="locked || (!partFlow && !row.factory)" inputmode="decimal" :aria-label="`${row.name}本次辅料数量`" />
        </td>
        <td><ElSelect v-if="partFlow" v-model="row.factory" :disabled="locked" :aria-label="`${row.name}辅料加工厂`">
          <ElOption v-for="factory in materialFactoryChoices" :key="factory.id" :value="factory.id" :label="factory.name">
            <OutsourcingFactoryOptionLabel :factory="factory" />
          </ElOption>
        </ElSelect><template v-else>{{ materialFactory(row.id)?.name || '总单未指定唯一加工厂' }}</template></td>
        <td><ElSelect v-model="row.zone" :disabled="locked || !row.factory" :aria-label="`${row.name}辅料库区`"><ElOption v-for="item in context?.material_rows?.find(item => item.bom_line_id === row.id)?.zones || []" :key="item.zone_id" :value="item.zone_id" :label="`${item.warehouse_name} / ${item.zone_name}（${dispatchAmount(item.available_quantity, materialSource(row.id)?.unit || '')}）`" /></ElSelect></td>
        </template>
      </tr></tbody></table></div></template>
      <label v-if="!groupEntry" class="form-field"><span>备注（选填）</span><ElInput v-model="remark" type="textarea" :rows="2" :disabled="locked" maxlength="2000" aria-label="本次备注" /></label>
    </template>
    <template #footer><ElButton :disabled="saving" @click="close">关闭</ElButton><ElButton v-if="!pending && ((message && !quantityIssueRow) || !mode)" :disabled="saving || loading || checkingPending" @click="reloadAction">重新加载</ElButton><template v-if="pending"><ElButton type="primary" :loading="saving || checkingPending" :disabled="storageError || identityBlocked || blocked || loading || checkingPending" @click="pending.kind === 'CORRECTION' ? checkCorrection() : postPending()">核对本次提交</ElButton><ElButton v-if="pending.kind === 'CORRECTION' && !pending.request_conflict" :disabled="saving || checkingPending || storageError || identityBlocked || blocked" @click="postPending">按原请求重试</ElButton></template><ElButton v-else-if="mode" type="primary" :disabled="locked || (tubeDispatch && !perLineSources && !context?.ready)" @click="submit">{{ mode === 'DISPATCH' ? '确认材料发出' : '确认入库' }}</ElButton></template>
  </component>
</template>

<style scoped lang="scss">
.plan-detail { display: flex; flex-direction: column; gap: 14px; min-height: 0; overflow: auto; }
.plan-detail > .panel { flex-shrink: 0; }
.group-plan-actions { display: flex; flex: auto; align-items: center; justify-content: flex-end; flex-wrap: wrap; min-width: 0; max-width: 100%; gap: 8px; }
.plan-context { display: flex; flex-wrap: wrap; gap: 12px 24px; margin: 12px 0; color: var(--erp-color-text-secondary); }
.printed-stock { display: grid; justify-items: start; gap: 2px; }
.print-stock-options { margin-top: 4px; justify-items: center; }
.print-stock-options :deep(.el-button) { height: auto; white-space: normal; }
.sewing-print-dispatch { margin-top: 16px; }
.sewing-print-dispatch > h3 { margin: 0 0 8px; }
.sewing-print-zone { min-width: 170px; }
.plan-row-source { min-width: 190px; }
.sewing-print-table :deep(.el-input) { min-width: 86px; }
.plan-summary { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 20px; border-top: 1px solid var(--erp-color-border); padding-top: 14px; }
.plan-summary > div { display: flex; flex-direction: column; gap: 6px; }
.plan-summary span, .plan-summary small { color: var(--erp-color-text-secondary); }
.plan-summary strong { font-size: 22px; color: var(--erp-color-brand); }
.plan-dispatch-source { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; min-height: 28px; }
.plan-quantity-issue { margin: 4px 0 0; text-align: left; color: var(--erp-color-danger); font-size: 12px; }
.plan-entry-table [data-quantity-issue] :deep(.el-input__wrapper) { box-shadow: 0 0 0 1px var(--erp-color-danger) inset; }
.plan-entry-table { min-width: 1040px; }
.plan-entry-table--tube { min-width: 1255px; }
.plan-entry-table--parts { min-width: 1600px; }
.sewing-dispatch-table .source-column { width: 190px; }
.sewing-dispatch-table td:first-child:not(.sewing-print-zone), .sewing-dispatch-table .num { white-space: nowrap; }
.sewing-dispatch-table td:first-child:not(.sewing-print-zone) { text-overflow: ellipsis; }
.plan-input-table { min-width: 1380px; }
.planned-material-table { min-width: 720px; }
.plan-entry-table th, .plan-entry-table td { padding: 8px 6px; white-space: normal; overflow-wrap: anywhere; }
.plan-entry-table .num { text-align: center; }
.plan-entry-table :deep(.el-input__inner) { text-align: center; }
.plan-quantity-table :deep(.el-input__inner) { text-align: center; }
.plan-entry-table :deep(.el-select) { width: 100%; }
.plan-material-table { min-width: 640px; }
.plan-material-table--parts { min-width: 1080px; }
.plan-action-status { min-height: 96px; padding: 16px 0; }
@media(max-width:900px) { .plan-summary { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
<style>
.plan-action-dialog .plan-fields { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; margin: 14px 0; }
.plan-action-dialog .plan-fields .el-date-editor { width: 100%; }
@media(max-width:900px) { .plan-action-dialog .plan-fields { grid-template-columns: 1fr; } }
</style>
