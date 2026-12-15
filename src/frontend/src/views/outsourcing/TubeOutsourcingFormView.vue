<script setup lang="ts">
import { allocateTubeQuantity, distinctPowderText, groupPowderLines, powderPurchaseReference, sumPowderCounts } from '@/utils/powderGroups'
import { compactDecimal } from '@/utils/compactDecimal'
import { createClientUuid } from '@/utils/clientUuid'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { isAxiosError, isCancel } from 'axios'
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage'
import { ElMessage, type SelectInstance } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import { useRoute, useRouter } from 'vue-router'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue'
import ComponentSourceMaterials from '@/components/outsourcing/ComponentSourceMaterials.vue'
import FabricPlanColors from '@/components/outsourcing/FabricPlanColors.vue'
import { groupFabricPlanRows, type PlanEntry as Entry } from '@/utils/fabricPlanGroups'
import { componentSourceColumns, materialSpecificationValue, type ComponentSourceField } from '@/utils/componentSourceColumns'
import { createTubeOrder, fetchTubeOptions, fetchTubeSource, findTubeOrder } from '@/api/tubeOutsourcing'
import { createPrintOrder, fetchPrintOptions, fetchPrintSource, findPrintOrder } from '@/api/cutPiecePrinting'
import { useAuthStore } from '@/stores/auth'
import type { OutsourcingPriceUnit, TubeMaterialRow, TubeOptions, TubeOrderInput, TubePendingOrderInput, TubeOrderResult, TubeSourceContext, TubeSourceKind, TubeSourceRow } from '@/types/tubeOutsourcing'
import { isCuttingSource, isDirectSource, tubeSourceLabels, tubeMeters, tubeQuantityError, tubeRoots, wholeTubeQuantity, tubeMaterialColumn } from '@/utils/tubeOutsourcing'
import { formatOutsourcingMoney, outsourcingLineAmount, outsourcingLineArea, outsourcingPriceError, sumOutsourcingAmounts, sumOutsourcingAreas } from '@/utils/outsourcingPrices'
import '@/styles/tubeOutsourcing.scss'

interface MaterialEntry extends TubeMaterialRow { quantity: string; factoryId: string; zoneId: string }
interface Column { key: string; label: string; width: number; num?: boolean; sourceField?: ComponentSourceField; legacyOnly?: boolean }
interface ProductSourceError { message: string; retryable: boolean }
interface ProductDraft { context: TubeSourceContext; rows: Entry[] }
type ChangeKind = 'task' | 'product' | 'source' | 'warehouse' | 'zone'

const auth = useAuthStore(), router = useRouter(), route = useRoute()
const printEntry = route.name === 'cut-piece-printing-new'
const sewingEntry = !printEntry && route.query.category === 'cutting'
const cutting = printEntry || sewingEntry
const categoryName = cutting ? '裁片' : '管材'
const materialName = cutting ? '辅料' : '五金'
const quantityUnit = cutting ? '套' : '支'
const options = ref<TubeOptions | null>(null), context = ref<TubeSourceContext | null>(null)
const partFlow = computed(() => context.value?.part_flow === true)
const printPieces = computed(() => printEntry || context.value?.screen_print_pieces === true)
const feesDeferred = computed(() => context.value?.fees_deferred === true)
const rowUnit = (row: TubeSourceRow) => row.unit || quantityUnit
const taskId = ref(''), productId = ref(''), source = ref<TubeSourceKind>(cutting ? 'CUTTING' : 'METAL')
const taskSelect = ref<SelectInstance>()
const productSelect = ref<SelectInstance>()
const returnDateField = ref<HTMLLabelElement>()
const planWorkspace = ref<HTMLElement>()
const direct = computed(() => isDirectSource(source.value))
const publicSemi = computed(() => ['PUBLIC_SEMI', 'PUBLIC_CUTTING', 'PUBLIC_PIECE', 'PUBLIC_PART'].includes(source.value))
const warehouseId = ref(''), zoneId = ref(''), rows = ref<Entry[]>([])
const productIds = ref<string[]>([])
const productDrafts = ref(new Map<string, ProductDraft>())
const proposedProductIds = ref<string[]>([])
const productRequests = ref(new Map<string, symbol>())
const productSourceErrors = ref(new Map<string, ProductSourceError>())
const productPicker = computed(() => !pending.value || Boolean(pending.value.products))
const selectedProductIds = computed(() => productIds.value.length ? productIds.value : productId.value ? [productId.value] : [])
const activeMaterial = ref<'tube' | 'hardware'>('tube')
const today = new Date()
const sendDate = ref(`${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}-${String(today.getDate()).padStart(2, '0')}`)
const returnDate = ref(''), defaultFactory = ref(''), remark = ref('')
const loading = ref(false), singleSourceLoading = ref(false), saving = ref(false), error = ref('')
const sourceLoading = computed(() => singleSourceLoading.value || productRequests.value.size > 0)
const sourceHint = ref('')
const dialog = ref<'' | 'change' | 'removeProducts' | 'confirm'>('')
const pendingChange = ref<{ kind: ChangeKind; value: string } | null>(null)
const pending = ref<TubePendingOrderInput | null>(null), storageError = ref(false)
const planMode = computed(() => !pending.value || pending.value.is_plan === true)
const sewingPlan = computed(() => sewingEntry && planMode.value && !printPieces.value)
const pendingScope = printEntry ? ':cut-piece-printing' : cutting ? ':cutting' : ''
const owned = useIdentityOwnedStorage({ storage: 'local', key: uid => `tube-outsourcing-pending:v1:${uid}${pendingScope}`, legacyKeys: [`tube-outsourcing-pending:v1:unknown${pendingScope}`] })
const identityBlocked = computed(() => !owned.isCurrent())
const storageReason = ref('本地请求记录无法安全读取或清理，已暂停新建，请先核对原请求结果。')
let pendingRaw: string | null = null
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
let sourceRequest = 0
let disposed = false

const labels = tubeSourceLabels
const entryCraft = computed(() => options.value?.crafts?.find(craft =>
  craft.outsourcing_code === (printEntry ? 'SCREEN_PRINTING' : sewingEntry ? 'SEWING' : 'POWDER_COATING')))
const tasks = computed(() => {
  const allTasks = options.value?.tasks || []
  if (!sewingEntry || pending.value) return allTasks
  const id = entryCraft.value?.id
  if (!id) return []
  return allTasks.map(task => ({ ...task, products: task.products.filter(product => product.craft_ids?.includes(id) && !product.active_sewing_plan) }))
    .filter(task => task.products.length)
})
const task = computed(() => tasks.value.find(item => item.id === taskId.value))

function duplicateProductLabels(options: { label: string }[]) {
  const seen = new Set<string>()
  const duplicates = new Set<string>()
  for (const { label } of options) {
    if (seen.has(label)) duplicates.add(label)
    seen.add(label)
  }
  return duplicates
}

const products = computed(() => {
  const candidates = (task.value?.products || []).map(item => ({
    ...item, label: `${item.product_name} · ${item.product_color_display || '颜色未填'}`,
  }))
  const sameColor = duplicateProductLabels(candidates)
  for (const item of candidates) {
    const spec = item.specification_display || item.specification
    if (sameColor.has(item.label) && spec) item.label += ` · ${spec}`
    if (item.product_number) item.label += ` · ${item.product_number}`
  }
  return candidates
})
const product = computed(() => products.value.find(item => item.id === productId.value))
const productGroups = computed(() => selectedProductIds.value.map(id => ({
  id, product: products.value.find(item => item.id === id),
  draft: productDrafts.value.get(id),
})))
const combined = computed(() => productPicker.value && selectedProductIds.value.length > 1)
const craftId = computed(() => pending.value?.craft_id || entryCraft.value?.id || '')
const orderName = computed(() => {
  if (printEntry) return '裁片丝印外发单'
  if (sewingEntry) {
    const craftName = pending.value && options.value?.crafts?.find(craft => craft.id === pending.value?.craft_id)?.name
    return `${craftName || '车缝'}外发单`
  }
  return planMode.value ? '管材委外加工单' : '管材外发单'
})
function productFactories(sourceContext: TubeSourceContext | null) {
  const available = sourceContext?.factories || options.value?.factories || []
  if (!sewingEntry) return available
  const own = sourceContext?.internal_sewing_factory_id
    ? available.find(item => item.id === sourceContext.internal_sewing_factory_id)
    : available.find(item => item.name === '本厂')
  return own && own !== available[0] ? [own, ...available.filter(factory => factory !== own)] : available
}
const factories = computed(() => productFactories(context.value))
const internalPart = (row: Entry, sourceContext = context.value) => Boolean(row.factoryId && row.factoryId === sourceContext?.internal_sewing_factory_id)
function selectPartFactory(row: Entry, id: string, sourceContext = context.value) {
  row.factoryId = id
  if (internalPart(row, sourceContext) && row.omittedQuantity === undefined) row.quantity = row.order_required
}
function changeQuantity(row: Entry, value: string, sourceContext: TubeSourceContext | null) {
  const entering = !(Number(row.quantity) > 0) && Number(value) > 0
  delete row.omittedQuantity
  row.quantity = value
  if (entering && !row.factoryId && sourceContext?.factories.some(factory => factory.id === defaultFactory.value)) {
    selectPartFactory(row, defaultFactory.value, sourceContext)
  }
}
function selectSewingPart(row: Entry, selected: boolean, sourceContext: TubeSourceContext | null) {
  if (selected) {
    const quantity = internalPart(row, sourceContext) ? row.order_required : row.omittedQuantity ?? row.order_required
    changeQuantity(row, quantity, sourceContext)
  } else {
    row.omittedQuantity = row.quantity
    row.quantity = ''
  }
}

const editorGroups = computed(() => {
  const groups = combined.value ? productGroups.value : [{
    id: productId.value, product: product.value, draft: { context: context.value, rows: rows.value },
  }]
  return groups.map(group => ({
    id: group.id, product: group.product, label: group.product?.label || '', context: group.draft?.context ?? null, rows: group.draft?.rows || [],
    factories: productFactories(group.draft?.context ?? null), loadError: productSourceErrors.value.get(group.id),
  }))
})
const groupedPrinting = computed(() => printEntry && combined.value)
const preparedGroups = computed(() => editorGroups.value.filter(group => group.rows.some(row => Number(row.quantity) > 0)))
const pieceDialogOpen = ref(false)
const pieceChanges = ref(new Map<string, boolean>())
const printPieceChoices = computed(() => {
  const choices = new Map<string, { key: string; name: string; parent: string; attributes: string[]; entries: { row: Entry; group: (typeof editorGroups.value)[number] }[] }>()
  for (const group of editorGroups.value) {
    for (const row of group.rows) {
      if (rowDisabled(row, group) || Number(row.order_required) <= 0) continue
      const name = row.part_name.trim(), parent = row.parent_name?.trim() || ''
      const fabrics = row.component_source_materials || []
      const attributes = [row.specification, rowUnit(row),
        ...(['name', 'fabric_spec', 'material', 'width', 'unit'] as const).map(field => fabrics.map(source => source[field]).join(' / ')),
        !fabrics.length && row.fabric_material, !fabrics.length && row.fabric_specification,
        ...['size', 'model', 'process', 'specification'].map(field => row.component_material_selection_snapshot?.attributes?.[field]),
      ].map(value => value ? String(value).trim() : '')
      // 选择的是各 BOM 中的对应裁片，款色和各自的物料编号不参与选择。
      const key = JSON.stringify([parent, name, attributes])
      const choice = choices.get(key) ?? { key, name, parent, attributes, entries: [] }
      choice.entries.push({ row, group })
      choices.set(key, choice)
    }
  }
  return [...choices.values()]
})
const printChoiceParts = computed(() => {
  const parts = new Map<string, typeof printPieceChoices.value>()
  for (const choice of printPieceChoices.value) {
    const siblings = parts.get(choice.parent)
    if (siblings) siblings.push(choice)
    else parts.set(choice.parent, [choice])
  }
  return Array.from(parts, ([parent, choices]) => ({ parent, choices: choices.map(choice => {
    const peers = choices.filter(other => other !== choice && other.name === choice.name)
    const detail = peers.length && (choice.attributes.find((v, i) => v && peers.every(other => other.attributes[i] !== v))
      || choice.attributes.filter((v, i) => v && peers.some(other => other.attributes[i] !== v)).join(' · '))
    return { ...choice, label: detail ? `${choice.name} · ${detail}` : choice.name,
      bomCount: new Set(choice.entries.map(({ group }) => group.id)).size }
  }) }))
})
const singlePrintPiece = computed(() => groupedPrinting.value
  && printPieceChoices.value.filter(choice => choice.entries.some(({ row }) => Number(row.quantity) > 0)).length === 1)
async function openPlanSelect(field: 'task' | 'product') {
  await nextTick()
  const disabled = field === 'task' ? locked.value : formLocked.value
  if (disabled || !canCreate.value || dialog.value || pieceDialogOpen.value) return
  const select = field === 'task' ? taskSelect.value : productSelect.value
  select?.focus?.()
  if (!select?.expanded) select?.toggleMenu?.()
}
async function highlightTaskMatch(event: Event) {
  if (event instanceof InputEvent && event.isComposing) return
  await nextTick()
  const select = taskSelect.value
  // 从“无匹配数据”直接粘贴有效单号时，组件可能仍未高亮任何可见项。
  if (select?.expanded && select.filteredOptionsCount && !select.hoverOption?.visible) select.navigateOptions('next')
}
const priceInputSelector = (sewingEntry ? 'tr:has(.sewing-part-check:checked) ' : '') + '.line-price input:not(:disabled)'
function focusFirstPrice() {
  // 用方向键在日历内移动也会更新日期，等选定收起后再转移焦点。
  if (returnDateField.value?.control?.getAttribute('aria-expanded') === 'true') return
  // 喷塑多款时首表是合计表，不能跳到下方收起的分款明细。
  const table = planWorkspace.value?.querySelector('.tube-table')
  const first = table?.querySelector<HTMLInputElement>(priceInputSelector)
  first?.focus()
  first?.select()
}
function focusNextPrice(event: KeyboardEvent) {
  if (event.isComposing || !(event.target instanceof HTMLInputElement)) return
  event.preventDefault()
  const prices = Array.from(event.target.closest('table')!.querySelectorAll<HTMLInputElement>(priceInputSelector))
  const next = prices[prices.indexOf(event.target) + 1]
  next?.focus()
  next?.select()
}
function openPieceDialog() {
  pieceChanges.value.clear()
  pieceDialogOpen.value = true
}
function applyPrintPieces() {
  for (const choice of printPieceChoices.value) {
    const checked = pieceChanges.value.get(choice.key)
    if (checked === undefined) continue
    for (const { row, group } of choice.entries) {
      if (Boolean(row.quantity) !== checked) selectPrintPiece(row, checked, group.factories)
    }
  }
  pieceDialogOpen.value = false
}
const tableGroups = computed(() => groupedPrinting.value ? editorGroups.value.map(group => ({
  ...group, rows: group.rows.filter(row => Number(row.quantity) > 0),
})).filter(group => group.rows.length || group.loadError) : editorGroups.value)
const fabricPlan = computed(() => cutting && combined.value && planMode.value &&
  editorGroups.value.some(group => group.rows.some(row => row.fabric_plan_part_key ||
    (sewingPlan.value && group.context?.sewing_inputs && row.component_source_materials?.length))))
const selectedProductQuantity = computed(() => {
  const totals = new Map<string, number>()
  for (const { product } of productGroups.value) {
    if (product) totals.set(product.unit, (totals.get(product.unit) || 0) + Number(product.quantity))
  }
  return [...totals].map(([unit, count]) => `${count.toLocaleString('zh-CN')} ${unit}`).join('、')
})
function tableLines(groups: typeof tableGroups.value) {
  const merged = fabricPlan.value ? groupFabricPlanRows(groups, returnDate.value) : []
  const firstRows = new Map(merged.map(line => [line.row, line]))
  return groups.map(group => ({ ...group, lines: group.rows
    .filter(row => !fabricPlan.value || firstRows.has(row)).map(row => ({ row, fabric: firstRows.get(row) })) }))
    .filter(group => group.lines.length || !group.rows.length || group.loadError)
}
const visibleGroups = computed(() => tableLines(tableGroups.value))
const confirmGroups = computed(() => dialog.value === 'confirm' && combined.value && !powderPlan.value
  ? tableLines(preparedGroups.value.map(group => ({ ...group, rows: group.rows.filter(row => Number(row.quantity) > 0) })))
  : [])
const commonFactories = computed(() => {
  const groups = editorGroups.value.filter(group => group.context?.ready)
  return (groups[0]?.factories || []).filter(factory => groups.every(group => group.factories.some(item => item.id === factory.id)))
})
function applyDefaultFactory(value: string) {
  defaultFactory.value = value || ''
  for (const group of editorGroups.value) {
    for (const row of group.rows) {
      if (rowDisabled(row, group)) continue
      if (Number(row.quantity) > 0) selectPartFactory(row, defaultFactory.value, group.context)
      else row.factoryId = ''
    }
  }
  if (value) void nextTick(() => returnDateField.value?.control?.focus())
}
const lineDate = (row: Entry) => row.returnDate ?? returnDate.value
const powderPlan = computed(() => planMode.value && !cutting && combined.value)
const showPowderProducts = ref(false)
const powderGroups = computed(() => groupPowderLines(editorGroups.value.flatMap(group =>
  group.rows.map(row => ({ group, row }))), ({ group, row }) => ({
    powder_stock_key: group.loadError || !group.context?.ready || row.blockers.length ? null : row.powder_stock_key, factory_id: row.factoryId,
    expected_return_date: lineDate(row), price_unit: row.priceUnit, unit_price: row.unitPrice, unit_area_sqm: row.unit_area_sqm,
  })).map(items => {
    const rows = items.map(item => item.row)
    const entered = rows.filter(row => row.quantity.trim())
    return { items, rows, first: items[0]!, purchase: powderPurchaseReference(rows),
      area: entered.length ? sumOutsourcingAreas(entered.map(row => outsourcingLineArea(row.quantity, row.unit_area_sqm))) : null,
      amount: entered.length ? sumOutsourcingAmounts(entered.map(row => outsourcingLineAmount(row.quantity, row.unitPrice, row.priceUnit, row.unit_area_sqm))) : null,
      total: rows.reduce((n, row) => n + Number(row.quantity || 0), 0) }
  }))
type PowderPlanRow = (typeof powderGroups.value)[number]
function changePowderTotal(line: PowderPlanRow, value: string) {
  if (!/^\d*$/.test(value) || !Number.isSafeInteger(Number(value))) { warn('计划数量请填写整支数。'); return }
  const counts = allocateTubeQuantity(Number(value), line.items.map(({ row }) => Number(row.order_required)))
  line.items.forEach(({ row, group }, i) => changeQuantity(row, String(counts[i]), group.context))
}
function applyDefaultDate(value: string | null) {
  returnDate.value = value || ''
  for (const group of editorGroups.value) {
    for (const row of group.rows) {
      if (!rowDisabled(row, group)) row.returnDate = null
    }
  }
  if (value) void nextTick(focusFirstPrice)
}
const planWarnings = computed(() => editorGroups.value.flatMap(group => {
  const reasons = [
    ...((group.rows.length || !combined.value || groupedPrinting.value) ? group.context?.blockers || [] : []),
    ...group.rows.filter(row => row.processing_not_enabled_reason).map(row => `${row.part_name}：${row.processing_not_enabled_reason}`),
  ]
  return reasons.map(reason => combined.value ? `${group.label}：${reason}` : reason)
}))
const eligibleZones = computed(() => (options.value?.zones || []).filter(item => item.warehouse_type === (publicSemi.value ? 'SEMI_FINISHED' : 'MATERIAL')))
const warehouses = computed(() => [...new Map(eligibleZones.value.map(item => [item.warehouse_id, { id: item.warehouse_id, name: item.warehouse_name }])).values()])
const zones = computed(() => eligibleZones.value.filter(item => item.warehouse_id === warehouseId.value))
const canCreate = computed(() => Boolean(auth.user?.is_superuser || auth.hasPermission(printEntry
  ? 'outsourcing.manage_cutpieceprinting' : 'outsourcing.add_outsourcingorder')))
const formLocked = computed(() => identityBlocked.value || loading.value || saving.value || Boolean(pending.value) || storageError.value)
const locked = computed(() => formLocked.value || sourceLoading.value)
const entered = computed(() => rows.value.filter(row => (wholeTubeQuantity(row.quantity) || 0) > 0))
// 旧版已提交的请求仍按原编号核对，随单材料只供回看。
const materialRows = computed<MaterialEntry[]>(() => {
  const saved = pending.value?.materials
  if (!saved?.length) return []
  const lines = new Map(saved.map(line => [line.bom_line_id, line]))
  return (context.value?.material_rows || []).filter(row => lines.has(row.bom_line_id)).map(row => {
    const line = lines.get(row.bom_line_id)!
    return { ...row, quantity: row.external_supply ? '' : line.quantity,
      factoryId: !row.external_supply && 'factory_id' in line ? line.factory_id : '',
      zoneId: row.external_supply ? '' : line.zone_id || '' }
  })
})
const planEntries = computed(() => combined.value
  ? productGroups.value.flatMap(({ draft }) => draft?.rows.filter(row => (wholeTubeQuantity(row.quantity) || 0) > 0)
    .map(row => ({ row, internal: row.factoryId === draft.context.internal_sewing_factory_id })) || [])
  : entered.value.map(row => ({ row, internal: internalPart(row) })))
function sharedLineValue(read: (row: Entry) => string, preset: string) {
  const entries = planEntries.value
  if (!entries.length) return preset
  const first = read(entries[0]!.row)
  return entries.every(({ row }) => read(row) === first) ? first : ''
}
const sharedFactory = computed(() => sharedLineValue(row => row.factoryId, defaultFactory.value))
const sharedDate = computed(() => sharedLineValue(lineDate, returnDate.value))
const totalText = computed(() => {
  if (!combined.value && !partFlow.value) return `${number(entered.value.reduce((sum, row) => sum + Number(row.quantity), 0))} ${quantityUnit}`
  const totals = new Map<string, number>()
  for (const { row } of planEntries.value) totals.set(rowUnit(row), (totals.get(rowUnit(row)) || 0) + Number(row.quantity))
  return [...totals].map(([unit, quantity]) => `${number(quantity)} ${unit}`).join('、') || '0'
})
const totalArea = computed(() => cutting ? null : sumOutsourcingAreas(planEntries.value.map(({ row }) => outsourcingLineArea(row.quantity, row.unit_area_sqm))))
const plannedAmount = computed(() => feesDeferred.value ? null : sumOutsourcingAmounts(planEntries.value
  .filter(entry => !entry.internal).map(({ row }) => outsourcingLineAmount(row.quantity, row.unitPrice, row.priceUnit, row.unit_area_sqm))))
const factoryCount = computed(() => new Set([...entered.value, ...materialRows.value].map(row => row.factoryId).filter(Boolean)).size)
const emptyMessage = computed(() => {
  if (loading.value || sourceLoading.value) return `正在加载${categoryName}${planMode.value ? 'BOM' : '及额度'}…`
  if (error.value) return error.value
  if (!taskId.value) return '选择生产任务单后，默认选中全部可选产品'
  if (!productId.value) return '请选择产品'
  if (cutting && !craftId.value) return printEntry ? '尚未配置丝印工艺' : '尚未配置车缝工艺'
  if (!planMode.value && !direct.value && !zoneId.value) return '请选择来源仓库和库区'
  return context.value?.blockers.join('；') || `该产品暂无可外发的${categoryName}部位`
})
const sourceColumns = (parts: boolean): Column[] => parts ? [
  ...(printPieces.value ? [{ key: 'select_piece', label: '丝印', width: 60 }] : []),
  ...(printPieces.value ? [{ key: 'parent_name', label: '所属部位', width: 130 }] : []),
  { key: 'part_name', label: printPieces.value ? '裁片' : '目标部位', width: 150 }, { key: 'specification', label: '规格', width: 160 },
  ...componentSourceColumns,
  { key: 'unit', label: '单位', width: 70 }, { key: 'order_required', label: printPieces.value ? '订单应印数量' : 'BOM需求', width: 110, num: true },
  ...(!printPieces.value ? [{ key: 'quantity', label: '计划回货数量', width: 150, num: true }] : []), { key: 'factory', label: '加工厂', width: 160 },
  { key: 'unit_price', label: printPieces.value ? '丝印单价' : '部位单价', width: 145, num: true },
  { key: 'planned_amount', label: '计划金额（元）', width: 130, num: true },
] : cutting ? [
  { key: 'part_name', label: '部位', width: 100 }, { key: 'fabric_material', label: '材质', width: 85 },
  { key: 'specification', label: '规格', width: 140 }, { key: 'fabric_color', label: '颜色', width: 90 },
  { key: 'pieces_per_set', label: '每套片数', width: 90, num: true }, { key: 'completed_craft_name', label: '加工状态', width: 100 },
  { key: 'order_required', label: '订单需求（套）', width: 110, num: true },
  ...(planMode.value ? [] : direct.value ? [{ key: 'current_reported_minimum', label: '报工完成（套）', width: 115, num: true }] : [{ key: 'stock_quantity', label: '库存（套）', width: 95, num: true }]),
  { key: 'max_quantity', label: planMode.value ? 'BOM参考（套）' : '最多可发（套）', width: 115, num: true },
  ...(planMode.value ? [{ key: 'purchase_reference', label: '采购入库参考（套）', width: 150, num: true }] : []),
  { key: 'quantity', label: planMode.value ? '计划委外（套）' : '本次外发（套）', width: 124, num: true },
  { key: 'factory', label: '加工厂', width: 160 }, { key: 'unit_price', label: '加工单价（元/套）', width: 145, num: true },
  { key: 'planned_amount', label: '计划金额（元）', width: 130, num: true },
] : [
  { key: 'part_name', label: '部位', width: 85 }, { key: 'material', label: '材质', width: 58 },
  { key: 'shape', label: '形状', width: 85 },
  { key: 'specification', label: '规格', width: 104 }, { key: 'thickness', label: '厚度 mm', width: 72 },
  { key: 'cutting_length_mm', label: '切割长度 mm', width: 96 }, { key: 'raw_color', label: '原料颜色', width: 83 },
  { key: 'order_required', label: '订单需求（支）', width: 102, num: true },
  ...(planMode.value || source.value === 'METAL' ? [] : [{ key: 'stock_quantity', label: source.value === 'RAW_PIPE' ? '库存（根）' : '库存（支）', width: 85, num: true }]),
  { key: 'max_quantity', label: planMode.value ? 'BOM参考（支）' : '最多可发（支）', width: 108, num: true },
  ...(planMode.value ? [{ key: 'purchase_reference', label: '采购入库参考（支）', width: 150, num: true }] : []),
  ...(!planMode.value && source.value === 'RAW_PIPE' ? [{ key: 'pieces_per_bar', label: '每根切割（支）', width: 104, num: true }, { key: 'raw_bar_length_m', label: '原材长度（米）', width: 108, num: true }] : []),
  { key: 'quantity', label: planMode.value ? '计划委外（支）' : '本次外发（支）', width: 124, num: true },
  ...(!planMode.value && source.value === 'RAW_PIPE' ? [{ key: 'roots', label: '折合（根）', width: 82, num: true }, { key: 'meters', label: '折合（米）', width: 99, num: true }] : []),
  { key: 'factory', label: '加工厂', width: 160 },
  { key: 'unit_area_sqm', label: '喷塑面积', width: 145, num: true },
  { key: 'price_unit', label: '计价方式', width: 105 },
  { key: 'unit_price', label: '加工单价', width: 145, num: true }, { key: 'planned_amount', label: '计划金额（元）', width: 130, num: true },
  { key: 'spray_color', label: '喷塑颜色', width: 85 },
]
const hasPartProducts = computed(() => editorGroups.value.some(group => group.context?.part_flow))
const mixedBomFormats = computed(() => combined.value && hasPartProducts.value &&
  editorGroups.value.some(group => group.context && !group.context.part_flow))
const columns = computed<Column[]>(() => {
  const base = sourceColumns(combined.value ? hasPartProducts.value : partFlow.value)
  if (planMode.value) base.splice(base.findIndex(column => column.key === 'factory') + 1, 0, { key: 'return_date', label: '预计回货日期', width: 164 })
  if (!combined.value) return base
  if (mixedBomFormats.value) {
    // 新旧 BOM 的共同字段用同一列，旧版独有的每套片数及采购参考仍可查看。
    const partKeys = new Set([...base.map(column => column.key), 'fabric_material', 'fabric_color'])
    const legacy = sourceColumns(false).filter(column => !partKeys.has(column.key)).map(column => ({ ...column, legacyOnly: true }))
    base.splice(base.findIndex(column => column.key === 'quantity'), 0, ...legacy)
  }
  return [{ key: 'product_label', label: fabricPlan.value ? '产品' : '产品及颜色', width: 210 }, ...base]
})
const tableWidth = computed(() => columns.value.reduce((sum, column) => sum + column.width, 0))
const powderColumns = computed(() => columns.value.filter(column => column.key !== 'product_label'))
const powderWidth = computed(() => powderColumns.value.reduce((sum, column) => sum + column.width, 0))
const partConfirmColumns = computed<Column[]>(() => [
  ...(printPieces.value ? [{ key: 'parent_name', label: '所属部位', width: 130 }] : []),
  { key: 'part_name', label: printPieces.value ? '裁片' : '部位', width: 160 }, { key: 'specification', label: '规格', width: 160 },
  ...componentSourceColumns,
  { key: 'factory', label: '加工厂', width: 200 }, { key: 'return_date', label: '预计回货日期', width: 160 },
  { key: 'quantity', label: printPieces.value ? '订单应印数量' : '计划回货数量', width: 160, num: true },
  ...(!feesDeferred.value ? [{ key: 'unit_price', label: '加工单价', width: 150, num: true },
    { key: 'planned_amount', label: '计划金额（元）', width: 150, num: true }] : []),
])
const partConfirmWidth = computed(() => partConfirmColumns.value.reduce((sum, column) => sum + column.width, 0))
const number = (value: unknown) => value === null || value === undefined || value === '' ? '—' : Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 2 })
const rootsText = (row: Entry) => tubeRoots(row.quantity, row.pieces_per_bar) === null ? (planMode.value ? '发货时换算' : '须整根') : number(tubeRoots(row.quantity, row.pieces_per_bar))
const metersText = (row: Entry) => tubeMeters(row.quantity, row) ?? (planMode.value ? '发货时换算' : '—')
const warn = (message: string) => { if (owned.isCurrent()) ElMessage.warning({ message, grouping: true, duration: 4000 }) }
const factoryName = (id: string) => factories.value.find(item => item.id === id)?.name || '—'
const materialNumber = (value: string) => Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 4 })
const materialZoneName = (row: MaterialEntry) => { const zone = row.zones.find(item => item.zone_id === row.zoneId); return zone ? `${zone.warehouse_name} / ${zone.zone_name}` : '—' }
function rowDisabled(row: Entry, group: (typeof editorGroups.value)[number]) {
  return (combined.value && !powderPlan.value && !fabricPlan.value ? formLocked.value : locked.value) || !canCreate.value || Boolean(group.loadError) || !group.context?.ready
    || (!planMode.value && !(wholeTubeQuantity(row.max_quantity) || 0)) || row.blockers.length > 0
}
function cellText(row: Entry, key: string): string {
  if (key === 'shape' || key === 'thickness' || key === 'spray_color') return tubeMaterialColumn(row, key)
  if (key === 'raw_bar_length_m') return row.raw_bar_length_m === null ? '—' : compactDecimal(Number(row.raw_bar_length_m).toFixed(2))
  if (['order_required', 'stock_quantity', 'pieces_per_bar'].includes(key)) return number(row[key as keyof Entry])
  return String(row[key as keyof Entry] ?? '—')
}
function legacySourceText(row: Entry, field: ComponentSourceField) {
  return ({ material: row.fabric_material, color: row.fabric_color, fabric_spec: row.fabric_specification } as Partial<Record<ComponentSourceField, string>>)[field] || '—'
}
function powderCellText(group: PowderPlanRow, key: string) {
  const { row, group: product } = group.first
  switch (key) {
    case 'order_required':
    case 'max_quantity': return number(sumPowderCounts(group.rows.map(item => item[key])))
    case 'purchase_reference': return number(group.purchase?.quantity)
    case 'quantity': return number(group.total)
    case 'factory': return product.factories.find(factory => factory.id === row.factoryId)?.name || '—'
    case 'return_date': return lineDate(row) || '—'
    case 'unit_area_sqm': return formatOutsourcingMoney(group.area, '—') + '㎡'
    case 'price_unit': return row.priceUnit === 'SQUARE_METER' ? '按㎡' : '按支'
    case 'unit_price': return formatOutsourcingMoney(row.unitPrice) + (row.priceUnit === 'SQUARE_METER' ? ' 元/㎡' : ' 元/支')
    case 'planned_amount': return group.rows.some(item => item.quantity.trim()) ? formatOutsourcingMoney(group.amount) : '—'
    default: return distinctPowderText(group.rows.map(item => cellText(item, key)))
  }
}
function errorText(cause: unknown, fallback: string): string {
  if (!isAxiosError(cause)) return cause instanceof Error ? cause.message : fallback
  const body = cause.response?.data as { error?: { message?: string }; detail?: string } | undefined
  return body?.error?.message || body?.detail || fallback
}
function cutPieceSourceError(cause: unknown): ProductSourceError {
  const retryable = isAxiosError(cause) && (cause.response
    ? [408, 502, 503, 504].includes(cause.response.status)
    : ['ERR_NETWORK', 'ECONNABORTED', 'ETIMEDOUT'].includes(cause.code ?? ''))
  const message = retryable ? '裁片资料暂时无法读取，请稍后重试' : errorText(cause, '裁片资料加载失败，请刷新后重试。')
  return { message, retryable }
}
function selectDefaultZone() {
  if (planMode.value && (!pending.value || pending.value.products)) return
  const selectedZone = eligibleZones.value.find(item => item.id === zoneId.value)
  if (selectedZone) warehouseId.value = selectedZone.warehouse_id
  if (!warehouses.value.some(item => item.id === warehouseId.value)) warehouseId.value = warehouses.value[0]?.id || ''
  if (!zones.value.some(item => item.id === zoneId.value)) zoneId.value = zones.value[0]?.id || ''
}
function hasAvailableQuantity(value: TubeSourceContext): boolean {
  return value.rows.some(row => (wholeTubeQuantity(row.max_quantity) || 0) > 0)
}
function sourceZoneCandidates(): string[] {
  if ((planMode.value && (!pending.value || pending.value.products)) || direct.value) return ['']
  if (!publicSemi.value) return zoneId.value ? [zoneId.value] : []
  const zoneIds = eligibleZones.value.map(item => item.id)
  const preferred = zoneIds.includes(zoneId.value) ? [zoneId.value] : []
  return [...new Set([...preferred, ...zoneIds])]
}
function clearRows() {
  const items = combined.value ? productGroups.value.flatMap(group => group.draft?.rows || []) : rows.value
  defaultFactory.value = ''
  items.forEach(row => { row.quantity = ''; row.factoryId = ''; row.returnDate = null; row.priceUnit = cutting ? 'PIECE' : 'SQUARE_METER'; row.unitPrice = '' })
}

function selectPrintPiece(row: Entry, selected: boolean, availableFactories = factories.value) {
  row.quantity = selected ? row.order_required : ''
  row.factoryId = selected && availableFactories.some(item => item.id === defaultFactory.value) ? defaultFactory.value : ''
  if (!selected) { row.returnDate = null; row.unitPrice = '' }
}

function planRows(result: TubeSourceContext, previousRows: Entry[], storedLines?: TubePendingOrderInput['lines']): Entry[] {
  const previous = new Map(previousRows.map(row => [row.component_identity, row]))
  const saved = new Map(storedLines?.map(line => [line.component_identity, line]))
  return result.rows.map(row => {
    const old = previous.get(row.component_identity)
    const stored = saved.get(row.component_identity)
    const quantity = result.screen_print_pieces ? (old?.quantity && !row.blockers.length ? row.order_required : '')
      : old?.quantity ?? (planMode.value ? row.order_required : '')
    const entry: Entry = { ...row, quantity: stored?.quantity ?? (storedLines ? '' : quantity), omittedQuantity: old?.omittedQuantity,
      factoryId: stored?.factory_id ?? old?.factoryId ?? '', returnDate: stored?.expected_return_date ?? old?.returnDate ?? null,
      unitPrice: stored ? stored.unit_price ?? '' : old?.unitPrice ?? '',
      priceUnit: stored ? stored.price_unit || 'PIECE' : old?.priceUnit || (cutting ? 'PIECE' : 'SQUARE_METER') }
    if (!stored && !old && Number(entry.quantity) > 0 && result.ready && !row.blockers.length && result.factories.some(item => item.id === defaultFactory.value)) {
      selectPartFactory(entry, defaultFactory.value, result)
    }
    return entry
  })
}

async function loadSource(preserve = true) {
  if (!owned.isCurrent()) return
  if (productPicker.value) {
    if (productId.value && (!cutting || craftId.value)) await loadPlanProduct(productId.value, preserve)
    else displayProduct()
    return
  }
  const request = ++sourceRequest
  productSourceErrors.value.clear()
  const sourceProductId = printEntry ? product.value?.id : product.value?.schedule_product_id
  if (!sourceProductId || (cutting && !craftId.value) || (!planMode.value && !direct.value && !zoneId.value)) {
    context.value = null; rows.value = []; sourceHint.value = ''; singleSourceLoading.value = false
    return
  }
  singleSourceLoading.value = true; error.value = ''
  const previousRows = preserve ? rows.value : []
  try {
    const candidates = sourceZoneCandidates()
    let selected: { zoneId: string; result: TubeSourceContext } | null = null
    let firstResult: { zoneId: string; result: TubeSourceContext } | null = null
    let lastCause: unknown = null
    for (const candidate of candidates) {
      if (request !== sourceRequest || disposed || !owned.isCurrent()) return
      try {
        owned.assertCurrent()
        const result = printEntry ? await fetchPrintSource(sourceProductId, craftId.value)
          : await fetchTubeSource({ schedule_product_id: sourceProductId, ...(planMode.value && (!pending.value || pending.value.products) ? { category: cutting ? 'cutting' as const : 'tube' as const, is_plan: true } : { source_kind: source.value, ...(planMode.value ? { is_plan: true } : {}), ...(direct.value ? {} : { zone_id: candidate }) }), ...(cutting ? { craft_id: craftId.value } : {}) })
        owned.assertCurrent()
        if (request !== sourceRequest) return
        firstResult ||= { zoneId: candidate, result }
        if (planMode.value || !publicSemi.value || hasAvailableQuantity(result)) {
          selected = { zoneId: candidate, result }
          break
        }
      } catch (cause) {
        if (isCancel(cause) || !owned.isCurrent() || request !== sourceRequest) return
        lastCause = cause
      }
    }
    if (!selected) selected = firstResult
    if (!selected) throw lastCause || new Error('未找到可用来源库区。')
    if (request !== sourceRequest || disposed || !owned.isCurrent()) return
    if (!planMode.value && !direct.value && selected.zoneId !== zoneId.value) {
      zoneId.value = selected.zoneId
      warehouseId.value = eligibleZones.value.find(item => item.id === selected!.zoneId)?.warehouse_id || ''
    }
    context.value = selected.result
    if (planMode.value && (!pending.value || pending.value.products)) source.value = selected.result.source_kind
    sourceHint.value = !planMode.value && publicSemi.value && !hasAvailableQuantity(selected.result)
      ? `当前半成品库各库区可用数量均为 0 ${quantityUnit}，请确认半成品已入库到正确库区。`
      : ''
    rows.value = planRows(selected.result, previousRows, pending.value?.lines)

  } catch (cause) {
    if (isCancel(cause) || request !== sourceRequest || disposed || !owned.isCurrent()) return
    sourceHint.value = ''
    const issue = cutting ? cutPieceSourceError(cause) : null
    if (!preserve || !issue?.retryable) context.value = null
    if (issue) productSourceErrors.value.set(productId.value, issue)
    else error.value = errorText(cause, `${categoryName}及额度加载失败，请重新加载。`)
  } finally { if (request === sourceRequest && !disposed && owned.isCurrent()) singleSourceLoading.value = false }
}
function displayProduct() {
  const draft = productDrafts.value.get(productId.value)
  context.value = draft?.context ?? null
  rows.value = draft?.rows ?? []
  if (draft) source.value = draft.context.source_kind
  sourceHint.value = ''
}

async function loadPlanProduct(id: string, preserve = true, savedLines?: TubePendingOrderInput['lines']) {
  const option = products.value.find(item => item.id === id)
  if (!option || (!printEntry && !option.schedule_product_id) || (cutting && !craftId.value) || !owned.isCurrent()) return
  const request = Symbol()
  productRequests.value.set(id, request)
  const current = () => !disposed && owned.isCurrent() && productRequests.value.get(id) === request
  const stored = savedLines ?? pending.value?.products?.find(group => group.product_line_id ? group.product_line_id === option.id : group.schedule_product_id === option.schedule_product_id)?.lines
  try {
    const result = printEntry ? await fetchPrintSource(option.id, craftId.value)
      : await fetchTubeSource({ schedule_product_id: option.schedule_product_id!, category: cutting ? 'cutting' : 'tube', ...(cutting ? { craft_id: craftId.value } : {}), is_plan: true })
    if (!current()) return
    const oldRows = preserve ? productDrafts.value.get(id)?.rows || [] : []
    productDrafts.value.set(id, { context: result, rows: planRows(result, oldRows, stored) })
    productSourceErrors.value.delete(id)
    if (id === productId.value) displayProduct()
  } catch (cause) {
    if (isCancel(cause) || !current()) return
    productSourceErrors.value.set(id, cutting ? cutPieceSourceError(cause) : { message: errorText(cause, '管材及额度加载失败，请重新加载。'), retryable: true })
  } finally {
    if (current()) productRequests.value.delete(id)
  }
}

async function refreshPlanSources() {
  if (!productPicker.value) return loadSource(true)
  const failed = selectedProductIds.value.filter(id => productSourceErrors.value.has(id))
  await Promise.all((failed.length ? failed : selectedProductIds.value).map(id => loadPlanProduct(id)))
}

function applyProductSelection(ids: string[]) {
  dialog.value = ''
  error.value = ''
  const previous = selectedProductIds.value
  for (const id of previous) {
    if (ids.includes(id)) continue
    productRequests.value.delete(id)
    productSourceErrors.value.delete(id)
    productDrafts.value.delete(id)
  }
  productIds.value = ids
  const added = ids.filter(id => !previous.includes(id))
  productId.value = added[added.length - 1] || (ids.includes(productId.value) ? productId.value : ids[0]) || ''
  displayProduct()
  for (const id of ids) {
    if (!productDrafts.value.has(id) && !productRequests.value.has(id) && !productSourceErrors.value.has(id)) void loadPlanProduct(id)
  }
}
function selectProducts(value: string[]) {
  if (formLocked.value) return
  const ids = value.filter(id => products.value.some(item => item.id === id))
  const removingEdits = productGroups.value.some(group => !ids.includes(group.id) && group.draft?.rows.some(rowEdited))
  if (removingEdits) { proposedProductIds.value = ids; dialog.value = 'removeProducts' }
  else void applyProductSelection(ids)
}
function rowEdited(row: Entry) {
  return row.omittedQuantity !== undefined || row.factoryId || row.returnDate !== null || row.unitPrice.trim() || (row.quantity.trim() && (printPieces.value || !planMode.value || row.quantity !== row.order_required))
}
async function applyChange() {
  const change = pendingChange.value
  if (!change || locked.value) return
  dialog.value = ''; pendingChange.value = null
  if (change.kind === 'task') {
    taskId.value = change.value
    productId.value = ''; productIds.value = []; defaultFactory.value = ''
    productDrafts.value.clear(); productRequests.value.clear(); productSourceErrors.value.clear()
    pieceChanges.value.clear()
    // 只在选定任务时默认全选，保留手动取消、指定产品入口和待核对请求的选择。
    applyProductSelection(products.value.map(item => item.id))
    if (products.value.length) await openPlanSelect('product')
    return
  }
  if (change.kind === 'product') productId.value = change.value
  if (change.kind === 'source') { source.value = change.value as TubeSourceKind; warehouseId.value = ''; zoneId.value = ''; selectDefaultZone() }
  if (change.kind === 'warehouse') { warehouseId.value = change.value; zoneId.value = zones.value[0]?.id || '' }
  if (change.kind === 'zone') zoneId.value = change.value
  rows.value = []; context.value = null
  await loadSource(false)
}
function requestChange(kind: ChangeKind, raw: unknown) {
  if (locked.value) return
  const value = typeof raw === 'string' ? raw : ''
  const current = { task: taskId.value, product: productId.value, source: source.value, warehouse: warehouseId.value, zone: zoneId.value }
  if (current[kind] === value) return
  pendingChange.value = { kind, value }
  if (rows.value.some(rowEdited) || ((kind === 'task' && productPicker.value) && [...productDrafts.value.values()].some(draft => draft.rows.some(rowEdited)))) dialog.value = 'change'
  else void applyChange()
}
function dateIssue(row: Entry) {
  const date = lineDate(row)
  return !date ? '请填写预计回货日期' : date < sendDate.value ? '预计回货日期不能早于计划发出日期' : ''
}
function validateActiveProduct(): boolean {
  if (!canCreate.value) { warn('当前账号没有新建外发单权限。'); return false }
  const loadError = productSourceErrors.value.get(productId.value)
  if (loadError) { warn(loadError.message); return false }
  if (!context.value?.ready || !product.value) { warn(context.value?.blockers.join('；') || emptyMessage.value); return false }
  if (!planMode.value && !direct.value && (!warehouseId.value || !zoneId.value)) { warn('请选择来源仓库和库区。'); return false }
  for (const row of rows.value) {
    if ((printPieces.value && !row.quantity) || row.omittedQuantity !== undefined) continue
    const issue = planMode.value
      ? row.quantity.trim() && wholeTubeQuantity(row.quantity) === null ? `${row.part_name}：计划数量须为非负整数。` : row.blockers.join('；')
      : tubeQuantityError(row.quantity, row, source.value === 'RAW_PIPE', rowUnit(row))
    if (issue) { warn(issue); return false }
    if (Number(row.quantity) > 0 && dateIssue(row)) { warn(`${row.part_name}：${dateIssue(row)}。`); return false }
    if ((wholeTubeQuantity(row.quantity) || 0) > 0 && !factories.value.some(factory => factory.id === row.factoryId)) { warn(`${row.part_name}：请选择一家加工厂。`); return false }
    if (!feesDeferred.value && (wholeTubeQuantity(row.quantity) || 0) > 0 && outsourcingPriceError(row.unitPrice)) { warn(`${row.part_name}：${outsourcingPriceError(row.unitPrice)}`); return false }
    if (!cutting && (wholeTubeQuantity(row.quantity) || 0) > 0 && row.priceUnit === 'SQUARE_METER'
        && outsourcingLineArea(row.quantity, row.unit_area_sqm) === null) {
      warn(`${row.part_name}：BOM缺少有效的单支喷塑面积，请完善BOM或改为按支计价。`); return false
    }
  }
  if (!entered.value.length) { warn(printPieces.value ? '请先勾选需要丝印的裁片。' : planMode.value ? '请至少填写一项大于0的计划数量。' : '请至少填写一项大于0的外发数量。'); return false }
  return true
}
function validate(): boolean {
  if (!sendDate.value) { warn('请填写计划发出日期。'); return false }
  if (!combined.value) return validateActiveProduct()
  if (!canCreate.value) return validateActiveProduct()
  for (const group of productGroups.value) {
    const draft = group.draft
    const label = group.product?.label || '所选产品'
    let issue = productSourceErrors.value.get(group.id)?.message || (!draft ? '正在加载计划明细' : !draft.context.ready ? draft.context.blockers.join('；') || '当前 BOM 不可用' : '')
    if (draft && !issue) {
      if (!printEntry && !draft.rows.some(row => (wholeTubeQuantity(row.quantity) || 0) > 0 || row.omittedQuantity !== undefined)) issue = '请至少填写一个部位的计划数量'
      for (const row of draft.rows) {
        if (!row.quantity.trim()) continue
        const qty = wholeTubeQuantity(row.quantity)
        if (qty === 0) continue
        const reason = qty === null ? '计划数量须为非负整数' : row.blockers[0] || dateIssue(row)
          || (!draft.context.factories.some(factory => factory.id === row.factoryId) ? '请选择加工厂' : outsourcingPriceError(row.unitPrice))
          || (!cutting && row.priceUnit === 'SQUARE_METER' && outsourcingLineArea(row.quantity, row.unit_area_sqm) === null ? 'BOM缺少有效的单支喷塑面积，请完善BOM或改为按支计价' : '')
        if (reason) { issue = `${row.part_name} · ${reason}`; break }
      }
    }
    if (issue) { warn(`${label}：${issue}`); return false }
  }
  if (!preparedGroups.value.length) { warn(sewingPlan.value ? '请至少勾选一个车缝部位。' : '请先选择需要丝印的裁片。'); return false }
  return true
}
function checkDispatch() { if (!locked.value && validate()) dialog.value = 'confirm' }
function clearPending(): boolean {
  if (!owned.isCurrent()) return false
  try {
    if (pendingRaw === null || !owned.removeIfUnchanged(pendingRaw)) {
      storageError.value = true; storageReason.value = '本地待核对记录已被其他页面更新，未清理新记录。请刷新后人工核对原请求。'
      warn(storageReason.value); return false
    }
    pending.value = null; pendingRaw = null; activeMaterial.value = 'tube'; return true
  } catch (cause) {
    if (isCancel(cause) || !owned.isCurrent()) return false
    storageError.value = true; warn('单据状态已确认，但本地请求记录未能清理。请恢复浏览器存储后刷新页面。'); return false
  }
}
async function saved(result: TubeOrderResult) {
  owned.assertCurrent()
  if (!result.id || !result.order_number || result.client_request_id !== pending.value?.client_request_id) throw new Error('保存结果不完整，请核对本次提交。')
  if (!clearPending()) return
  dialog.value = ''; clearRows()
  ElMessage.success({ message: result.is_plan ? `已保存委外总单 ${result.order_number}，可分次登记实际外发。` : `已保存外发单 ${result.order_number}，数量已预留。`, duration: 6000 })
  owned.assertCurrent()
  await router.push({ name: printEntry ? 'cut-piece-printing-detail' : 'workshop-outsourcing-tube-detail', params: { id: result.id } })
  owned.assertCurrent()
}
async function resumeEditing(freshRequest: boolean) {
  if (freshRequest) return clearPending()
  // 回读原请求时使用完整清单，重新开放编辑前切回建单范围。
  try {
    const available = await fetchOptions(true)
    if (!clearPending()) return false
    options.value = available
  } catch (cause) {
    if (isCancel(cause) || !owned.isCurrent()) return false
    error.value = errorText(cause, '可建单产品加载失败，原请求已保留，请稍后重新核对。')
    return false
  }
  if (!task.value) taskId.value = ''
  if (productIds.value.length) {
    const availableIds = productIds.value.filter(id => products.value.some(option => option.id === id))
    if (availableIds.length !== productIds.value.length) applyProductSelection(availableIds)
  } else if (!product.value) {
    productId.value = ''; context.value = null; rows.value = []
  }
  return true
}
async function postPending(freshRequest = false) {
  const request = pending.value
  if (!request || storageError.value || !storageAvailable()) return
  try {
    owned.assertCurrent()
    const result = await (printEntry ? createPrintOrder : createTubeOrder)(request)
    owned.assertCurrent()
    await saved(result)
    owned.assertCurrent()
  } catch (cause) {
    // 旧POST的catch绝不能在新身份下启动原UUID查询或重放。
    if (isCancel(cause) || !owned.isCurrent()) return
    const status = isAxiosError(cause) ? cause.response?.status : undefined
    if (!freshRequest && (status === 403 || status === 404)) {
      error.value = `${errorText(cause, '当前无法保存。')} 原提交结果仍需核对，已保留原请求编号及内容。`
      warn(error.value); return
    }
    const serverError = isAxiosError(cause) ? cause.response?.data?.error : null
    if (status === 409 && request.products && serverError?.code === 'SEWING_GROUP_PRODUCT_CONFLICT') {
      const affected = products.value.find(option => serverError.meta?.product_line_id ? option.id === serverError.meta.product_line_id : option.schedule_product_id === serverError.meta?.schedule_product_id)
      if (!await resumeEditing(freshRequest)) return
      dialog.value = ''
      if (affected) {
        const original = request.products.find(group => group.product_line_id ? group.product_line_id === affected.id : group.schedule_product_id === affected.schedule_product_id)
        await loadPlanProduct(affected.id, true, original?.lines)
        if (!owned.isCurrent()) return
      }
      warn([affected?.label, errorText(cause, '请重新核对此产品后保存。')].filter(Boolean).join(' · '))
      return
    }
    if (status && [400, 403, 404, 412, 428].includes(status)) {
      const legacyRequest = request.lines.some(line => line.unit_price === undefined || (!cutting && line.price_unit === undefined))
        || request.materials?.some(line => 'component_identity' in line)
      if (!await resumeEditing(freshRequest)) return
      dialog.value = ''
      if (request.is_plan && !request.products && context.value && !productDrafts.value.has(productId.value)) {
        productDrafts.value.set(productId.value, { context: context.value, rows: rows.value })
      }
      const needsRefresh = status === 412 || status === 428
        || (sewingEntry && request.craft_id !== craftId.value)
        || (status === 400 && (request.is_plan !== true || !isDirectSource(request.source_kind)))
      if (needsRefresh) { await refreshPlanSources(); if (!owned.isCurrent()) return }
      const message = errorText(cause, '未能保存，请检查填写内容。')
        + (status === 400 && legacyRequest ? ' 这是旧格式请求，请重新填写加工单价并核对加工厂后保存。' : '')
        + (needsRefresh ? context.value ? ' 已刷新额度，请重新核对后保存。' : ' 请刷新额度后重新核对。' : '')
      if (status === 403 || status === 404) error.value = message
      warn(message)
      return
    }
    // 超时不能视为失败：仅同一身份继续按原编号查询。
    owned.assertCurrent()
    await recoverPending(false)
    if (!owned.isCurrent()) return
  }
}
async function recoverPending(allowRetry: boolean) {
  const request = pending.value
  if (!request || !owned.isCurrent() || storageError.value) return
  try {
    owned.assertCurrent()
    const result = await (printEntry ? findPrintOrder : findTubeOrder)(request.client_request_id)
    owned.assertCurrent()
    await saved(result)
    owned.assertCurrent()
  } catch (cause) {
    if (isCancel(cause) || !owned.isCurrent()) return
    if (isAxiosError(cause) && cause.response?.status === 404) {
      if (allowRetry) {
        owned.assertCurrent()
        await postPending()
      } else {
        error.value = '暂未查到这笔外发单，填写内容已保留。点右下角“核对本次提交”，系统会先查单，再按原编号重试。'
      }
    } else {
      error.value = '暂时无法查询这笔外发单的保存结果，填写内容已保留。稍后点右下角“核对本次提交”。'
    }
  }
}
async function save() {
  if (!owned.isCurrent() || saving.value || storageError.value || !storageAvailable()) return
  if (!pending.value) {
    const sourceProductId = printEntry ? product.value?.id : product.value?.schedule_product_id
    if (!validate() || !context.value || !sourceProductId) return
    try {
      if (owned.read() !== null) { warn('另一个页面有待核对的提交，请刷新本页核对后再新建。'); return }
    } catch (cause) { if (isCancel(cause) || !owned.isCurrent()) return; storageError.value = true; warn('浏览器无法读取待核对请求，本次尚未提交。请允许本站本地存储后重试。'); return }
    const included = preparedGroups.value.map(group => {
      const draft = group.context!
      const reference = printEntry ? { product_line_id: group.id } : { schedule_product_id: products.value.find(option => option.id === group.id)!.schedule_product_id! }
      return { ...reference, source_kind: draft.source_kind, source_revision: draft.source_revision,
        lines: group.rows.filter(row => (wholeTubeQuantity(row.quantity) || 0) > 0).map(row => ({
          component_identity: row.component_identity, quantity: String(wholeTubeQuantity(row.quantity)), factory_id: row.factoryId,
          expected_return_date: lineDate(row), ...(!cutting ? { price_unit: row.priceUnit } : {}), unit_price: draft.fees_deferred ? null : row.unitPrice.trim(),
        })),
      }
    })
    const payload: TubeOrderInput = {
      is_plan: true,
      client_request_id: createClientUuid(), ...included[0]!,
      ...(included.length > 1 ? { products: included } : {}),
      zone_id: null, ...(cutting ? { craft_id: craftId.value } : {}),
      planned_dispatch_date: sendDate.value, expected_return_date: planEntries.value.reduce((latest, { row }) => lineDate(row) > latest ? lineDate(row) : latest, ''), remark: remark.value.trim(),
    }
    try { const raw = JSON.stringify(payload); owned.write(raw); pendingRaw = raw }
    catch (cause) { if (isCancel(cause) || !owned.isCurrent()) return; storageError.value = true; warn('浏览器无法保存请求编号，本次尚未提交。请允许本站本地存储后重试。'); return }
    pending.value = payload
    saving.value = true; error.value = ''
    try { await postPending(true) } finally { if (owned.isCurrent()) saving.value = false }
  } else {
    saving.value = true; error.value = ''
    try { await recoverPending(true) } finally { if (owned.isCurrent()) saving.value = false }
  }
}
function fetchOptions(forCreation: boolean) {
  return printEntry ? fetchPrintOptions(forCreation) : fetchTubeOptions(cutting ? 'cutting' : undefined, forCreation)
}
async function initialize() {
  if (!owned.isCurrent()) return
  loading.value = true; error.value = ''
  try {
    owned.assertCurrent()
    const result = await fetchOptions(!pending.value)
    owned.assertCurrent()
    options.value = result
    if (!planMode.value && !pending.value && typeof route.query.source_kind === 'string' && options.value.source_kinds.some(item => item.value === route.query.source_kind)) source.value = route.query.source_kind as TubeSourceKind
    if (!planMode.value && !pending.value && typeof route.query.zone_id === 'string') zoneId.value = route.query.zone_id
    if (!planMode.value && !pending.value && !options.value.source_kinds.some(item => item.value === source.value)) source.value = options.value.source_kinds[0]?.value || (cutting ? 'CUTTING' : 'METAL')
    const scheduleId = pending.value?.schedule_product_id || (typeof route.query.schedule_product_id === 'string' ? route.query.schedule_product_id : '')
    const lineId = printEntry && (pending.value?.product_line_id || route.query.product_line_id)
    for (const item of tasks.value) {
      const found = item.products.find(candidate => lineId ? candidate.id === lineId : scheduleId && candidate.schedule_product_id === scheduleId)
      if (found) {
        taskId.value = item.id
        productId.value = found.id
        break
      }
    }
    selectDefaultZone()
    if (productPicker.value) loading.value = false
    if (pending.value?.products) {
      productIds.value = pending.value.products.flatMap(group => products.value.filter(candidate => group.product_line_id ? candidate.id === group.product_line_id : candidate.schedule_product_id === group.schedule_product_id).map(candidate => candidate.id))
      await refreshPlanSources()
    } else {
      await loadSource(false)
      if (!taskId.value && tasks.value.length) await openPlanSelect('task')
    }
  } catch (cause) { if (isCancel(cause) || !owned.isCurrent()) return; error.value = errorText(cause, '外发基础选项加载失败，请重新加载。') }
  finally { if (owned.isCurrent()) loading.value = false }
}
onMounted(async () => {
  if (!storageAvailable()) return
  try {
    const raw = owned.read()
    pendingRaw = raw
    if (raw !== null) {
      const value = JSON.parse(raw) as TubePendingOrderInput
      const textFields = [value?.client_request_id, value?.source_revision, (printEntry && value?.product_line_id) || value?.schedule_product_id, value?.planned_dispatch_date, value?.expected_return_date]
      if (!textFields.every(item => typeof item === 'string' && item.length > 0)
        || typeof value?.remark !== 'string'
        || (value.zone_id !== null && typeof value.zone_id !== 'string')
        || !Array.isArray(value.lines) || !value.lines.length
        || !value.lines.every(line => line && typeof line.component_identity === 'string' && typeof line.factory_id === 'string' && typeof line.quantity === 'string' && (wholeTubeQuantity(line.quantity) || 0) > 0
          && (line.price_unit === undefined || line.price_unit === 'PIECE' || line.price_unit === 'SQUARE_METER')
          && (line.unit_price === null || line.unit_price === undefined || (typeof line.unit_price === 'string' && !outsourcingPriceError(line.unit_price))))
        || (value.materials !== undefined && (!Array.isArray(value.materials) || !value.materials.every(line => line
          && typeof line.bom_line_id === 'string' && (typeof line.zone_id === 'string' || (value.is_plan === true && line.zone_id === undefined))
          && (('factory_id' in line && typeof line.factory_id === 'string') || ('component_identity' in line && typeof line.component_identity === 'string'))
          && typeof line.quantity === 'string' && /^\d+(?:\.\d{1,4})?$/.test(line.quantity) && Number(line.quantity) > 0)))
        || (value.materials?.length && typeof value.material_source_revision !== 'string')
        || !(value.source_kind in labels) || isCuttingSource(value.source_kind) !== cutting
        || (cutting && (typeof value.craft_id !== 'string' || !value.craft_id))) throw new Error('记录不完整')
      if (value.products !== undefined && (!Array.isArray(value.products) || value.is_plan !== true || value.products.length < 2 || !value.products.every(group =>
        (printEntry ? group.product_line_id : group.schedule_product_id) && group.source_revision && group.source_kind in labels && isCuttingSource(group.source_kind) === cutting && Array.isArray(group.lines)
        && group.lines.length && group.lines.every(line => line.component_identity && line.factory_id && (wholeTubeQuantity(line.quantity) || 0) > 0 && !outsourcingPriceError(line.unit_price ?? ''))))) throw new Error('多产品记录不完整')
      pending.value = value; source.value = value.source_kind; zoneId.value = value.zone_id || ''
      sendDate.value = value.planned_dispatch_date; returnDate.value = value.expected_return_date; remark.value = value.remark
    }
  } catch (cause) { if (isCancel(cause) || !owned.isCurrent()) return; storageError.value = true; error.value = '本地待核对请求记录无法读取，已暂停新建。请先确认之前的提交结果。'; return }
  await initialize()
  if (!owned.isCurrent()) return
  if (pending.value) { saving.value = true; try { await recoverPending(false) } finally { if (owned.isCurrent()) saving.value = false } }
})
onBeforeUnmount(() => { disposed = true; sourceRequest += 1 })
</script>

<template>
  <section class="tube-outsourcing-page tube-outsourcing-form erp-glass-form">
    <header class="page-heading"><div class="title-row"><h1>新建{{ orderName }}</h1><span v-if="!planMode" class="status">{{ labels[source] }}</span></div></header>
    <ElAlert v-if="identityBlocked" title="身份尚未核验或已变化，已暂停本页操作。请核验身份后重新打开本页。" type="warning" :closable="false" show-icon />
    <ElAlert v-if="storageError" :title="storageReason" type="warning" :closable="false" show-icon />
    <ElAlert v-if="!canCreate" title="当前账号没有新建外发单权限。" type="warning" :closable="false" show-icon />
    <ElAlert v-if="error" :title="error" :type="pending ? 'warning' : 'error'" :closable="false" show-icon><ElButton v-if="!pending && !storageError" link @click="initialize">重新加载</ElButton></ElAlert>
    <section class="panel">
      <div class="field-grid dispatch-fields">
        <label class="form-field" title="生产任务单" @input="highlightTaskMatch">
          <ElSelect ref="taskSelect" :model-value="taskId" :disabled="locked || !canCreate" :loading="loading"
            @update:model-value="requestChange('task', $event)" filterable clearable default-first-option
            aria-label="生产任务单" placeholder="选择生产任务单" :no-data-text="`暂无可建${orderName}的生产任务`">
            <ElOption v-for="item in tasks" :key="item.id" :label="item.task_number" :value="item.id" />
          </ElSelect>
        </label>
        <label class="form-field" title="产品">
          <ElSelect ref="productSelect" :class="{ 'sewing-product-picker': productPicker }" :multiple="productPicker" :model-value="productPicker ? selectedProductIds : productId"
            @update:model-value="productPicker ? selectProducts($event) : requestChange('product', $event)"
            :disabled="!taskId || (productPicker ? formLocked : locked) || !canCreate" filterable clearable aria-label="产品" placeholder="选择产品" popper-class="outsourcing-product-options">
            <template #tag="{ data }">
              <span v-if="data.length" class="sewing-product-selection" :title="data.length === 1 ? data[0]?.currentLabel : undefined">{{ data.length === 1 ? data[0]?.currentLabel : `已选 ${data.length} 项` }}</span>
            </template>
            <ElOption v-for="item in products" :key="item.id" :label="item.label" :value="item.id">
              <span>{{ item.label }}</span>
              <small class="outsourcing-product-details">
                <span>规格 {{ item.specification_display || item.specification || '—' }}</span>
                <span>材质 {{ item.material || '—' }}</span>
              </small>
            </ElOption>
          </ElSelect>
        </label>
        <label v-if="!planMode" class="form-field" title="材料来源"><ElSelect :model-value="source" :disabled="locked || !canCreate" @update:model-value="requestChange('source', $event)" aria-label="材料来源" placeholder="选择材料来源"><ElOption v-for="item in options?.source_kinds || []" :key="item.value" :label="item.label" :value="item.value" /></ElSelect></label>
        <label class="form-field" title="计划发出日期"><ElDatePicker v-model="sendDate" :disabled="locked || !canCreate" aria-label="计划发出日期" type="date" format="YYYY-MM-DD" value-format="YYYY-MM-DD" placeholder="计划发出日期" /></label>
        <label v-if="!planMode" class="form-field" title="预计回货日期"><ElDatePicker v-model="returnDate" :disabled="locked || !canCreate" aria-label="预计回货日期" type="date" format="YYYY-MM-DD" value-format="YYYY-MM-DD" placeholder="预计回货日期" /></label>
        <template v-if="!planMode && !direct">
          <label class="form-field" title="来源仓库"><ElSelect :model-value="warehouseId" :disabled="locked || !canCreate" @update:model-value="requestChange('warehouse', $event)" aria-label="来源仓库" placeholder="选择来源仓库"><ElOption v-for="item in warehouses" :key="item.id" :label="item.name" :value="item.id" /></ElSelect></label>
          <label class="form-field" title="库区"><ElSelect :model-value="zoneId" :disabled="locked || !canCreate" @update:model-value="requestChange('zone', $event)" aria-label="库区" placeholder="选择库区"><ElOption v-for="item in zones" :key="item.id" :label="item.name" :value="item.id" /></ElSelect></label>
        </template>
        <label v-else-if="!planMode" class="form-field" title="数量单位"><ElInput :model-value="source === 'CUTTING' ? '车间裁片 · 按行单位' : partFlow ? '车缝完成部位 · 按行单位' : cutting ? '车缝完成裁片 · 套' : '已加工短管 · 支'" aria-label="数量单位" disabled /></label>
      </div>
    </section>
    <section ref="planWorkspace" class="panel workspace" v-loading="sourceLoading && (!combined || powderPlan || fabricPlan)">
      <div class="section-heading dispatch-detail-heading">
        <div class="dispatch-detail-title"><h2>{{ planMode ? '委外计划明细' : '外发明细' }}</h2><span v-if="fabricPlan" class="muted">所选成品 {{ selectedProductQuantity }}</span><div v-if="!combined && !printEntry && (!cutting || materialRows.length)" class="tube-material-tabs" role="tablist" aria-label="外发材料分类"><button type="button" role="tab" :aria-selected="activeMaterial === 'tube'" aria-controls="tube-items" @click="activeMaterial = 'tube'">{{ categoryName }}</button><button v-if="materialRows.length" type="button" role="tab" :aria-selected="activeMaterial === 'hardware'" aria-controls="hardware-items" :disabled="!context?.material_rows" @click="activeMaterial = 'hardware'">{{ materialName }} {{ materialRows.length }}</button></div><span v-if="!printEntry" class="muted">{{ planMode ? '填写计划数量并选择加工厂；空白或0不纳入本单' : '' }}</span></div>
        <div class="plan-defaults">
          <template v-if="planMode">
            <label class="form-field" title="统一加工厂"><span>统一加工厂</span>
              <ElSelect :model-value="sharedFactory" @update:model-value="applyDefaultFactory"
                :disabled="locked || !canCreate || !commonFactories.length" aria-label="统一加工厂" placeholder="选择加工厂" filterable clearable>
                <ElOption v-for="factory in commonFactories" :key="factory.id" :value="factory.id" :label="factory.name" />
              </ElSelect>
            </label>
            <label ref="returnDateField" class="form-field" title="统一预计回货日期"><span>统一预计回货日期</span>
              <ElDatePicker :model-value="sharedDate" @update:model-value="applyDefaultDate"
                :disabled="locked || !canCreate" aria-label="统一预计回货日期" type="date" format="YYYY-MM-DD" value-format="YYYY-MM-DD" placeholder="选择日期" />
            </label>
          </template>
          <ElButton v-if="groupedPrinting" type="primary" plain :disabled="locked || !canCreate || !printPieceChoices.length" @click="openPieceDialog">选择裁片</ElButton>
          <ElButton :icon="Refresh"  :disabled="locked || !product" @click="refreshPlanSources()">{{ planMode ? '刷新BOM' : '刷新额度' }}</ElButton>
        </div>
      </div>
      <div v-if="hasPartProducts && !printPieces && !(sewingEntry && planMode)" class="notice">按部位填写目标，后续可分次发出、分次回货。</div>
      <div v-if="sourceHint && !combined" class="notice warning">{{ sourceHint }}</div>
      <div v-for="reason in planWarnings" :key="reason" class="notice warning">{{ reason }}</div>
      <div v-if="powderPlan" class="tube-table-wrap"><table class="erp-table-editor tube-table" :style="{ minWidth: powderWidth + 'px' }">
        <colgroup><col v-for="column in powderColumns" :key="column.key" :style="{ width: column.width + 'px' }" /></colgroup>
        <thead><tr><th v-for="column in powderColumns" :key="column.key" :class="{ num: column.num }">{{ column.label }}</th></tr></thead>
        <tbody><tr v-for="g in powderGroups" :key="g.first.group.id + g.first.row.component_identity">
          <td v-for="column in powderColumns" :key="column.key" :class="{ num: column.num }">
            <ProcessingMaterialDetails v-if="column.key === 'part_name'" :materials="g.first.row" :alternatives="g.rows">{{ powderCellText(g, column.key) }}</ProcessingMaterialDetails>
            <ElInput v-else-if="column.key === 'quantity'" :model-value="g.total ? String(g.total) : ''" inputmode="numeric" :disabled="rowDisabled(g.first.row, g.first.group)" :aria-label="g.first.row.part_name + '合计支数'" @update:model-value="changePowderTotal(g,$event)"><template #suffix>支</template></ElInput>
            <ElSelect v-else-if="column.key === 'factory'" :model-value="g.first.row.factoryId" :disabled="rowDisabled(g.first.row, g.first.group)" :aria-label="g.first.row.part_name + '合计加工厂'" filterable clearable placeholder="选择加工厂" @update:model-value="(v: string) => g.items.forEach(({row,group}) => selectPartFactory(row,v,group.context))"><ElOption v-for="f in g.first.group.factories.filter(f => g.items.every(i => i.group.factories.some(o => o.id === f.id)))" :key="f.id" :value="f.id" :label="f.name" /></ElSelect>
            <ElDatePicker v-else-if="column.key === 'return_date'" :model-value="lineDate(g.first.row)" :disabled="rowDisabled(g.first.row,g.first.group)" :aria-label="g.first.row.part_name + '合计预计回货日期'" type="date" value-format="YYYY-MM-DD" @update:model-value="(v: string) => g.items.forEach(i => i.row.returnDate = v || '')" />
            <ElSelect v-else-if="column.key === 'price_unit'" :model-value="g.first.row.priceUnit" :disabled="rowDisabled(g.first.row,g.first.group)" :aria-label="g.first.row.part_name + '合计计价方式'" @update:model-value="(v: OutsourcingPriceUnit) => g.items.forEach(i => i.row.priceUnit = v)"><ElOption label="按㎡" value="SQUARE_METER" /><ElOption label="按支" value="PIECE" /></ElSelect>
            <ElInput v-else-if="column.key === 'unit_price'" class="line-price" @keydown.enter="focusNextPrice" :model-value="g.first.row.unitPrice" inputmode="decimal" :disabled="rowDisabled(g.first.row,g.first.group)" :aria-label="g.first.row.part_name + '合计加工单价'" placeholder="填写单价" @update:model-value="(v: string) => g.items.forEach(i => i.row.unitPrice = v)"><template #suffix>元/{{ g.first.row.priceUnit === 'SQUARE_METER' ? '㎡' : '支' }}</template></ElInput>
            <b v-else-if="column.key === 'max_quantity'" :class="Number(g.first.row.max_quantity) ? 'brand' : 'muted'">{{ powderCellText(g, column.key) }}</b>
            <span v-else-if="column.key === 'purchase_reference'" class="purchase-reference" :title="g.purchase?.conversion_note || '暂无采购入库参考数据'"><b>{{ powderCellText(g, column.key) }}</b></span>
            <span v-else class="cell-text" :title="powderCellText(g, column.key)">{{ powderCellText(g, column.key) }}</span>
          </td>
        </tr></tbody></table></div>
      <ElButton v-if="powderPlan" link @click="showPowderProducts = !showPowderProducts">{{ showPowderProducts ? '收起各款明细' : '查看或调整各款分配' }}</ElButton>
      <div v-show="(!powderPlan || showPowderProducts || editorGroups.some(g => g.loadError)) && (combined || activeMaterial === 'tube')" id="tube-items" class="tube-table-wrap" :class="{ 'is-empty': !combined && !rows.length }"><table class="erp-table-editor tube-table" :class="{ 'single-print-piece': singlePrintPiece }" :style="{ minWidth: `${tableWidth}px` }"><colgroup><col v-for="column in columns" :key="column.key" :style="{ width: `${column.width}px` }" /></colgroup><thead><tr><th v-for="column in columns" :key="column.key" :class="{ num: column.num }">{{ column.label }}</th></tr></thead>
      <tbody v-for="group in visibleGroups" :key="group.id" class="product-lines">
        <tr v-if="group.loadError">
          <td v-if="combined">{{ group.label }}</td>
          <td :colspan="combined ? columns.length - 1 : columns.length">
            <span role="alert">{{ group.loadError.message }}</span>
            <ElButton v-if="group.loadError.retryable" link type="primary" :disabled="formLocked || singleSourceLoading || productRequests.has(group.id)"
              @click="productPicker ? loadPlanProduct(group.id) : loadSource()">重新加载</ElButton>
          </td>
        </tr>
        <tr v-for="{ row, fabric } in group.lines" :key="row.component_identity"><td v-for="column in columns" :key="column.key" :class="{ num: column.num }" :title="column.key === 'max_quantity' && row.blockers.length ? row.blockers.join('；') : undefined">
          <span v-if="column.key === 'product_label'" class="plan-product-label" :title="fabric?.productLabel || group.label">{{ fabric?.productLabel || group.label }}</span>
          <FabricPlanColors v-else-if="fabric && (column.key === 'source_color' || column.key === 'fabric_color')" :colors="fabric.colors" label="产品颜色" :unit="rowUnit(row)" />
          <template v-else-if="fabric && column.key === 'order_required'">{{ number(fabric.demand) }}</template>
          <template v-else-if="column.legacyOnly && group.context?.part_flow">—</template>
          <input v-else-if="column.key === 'select_piece'" type="checkbox" :checked="!!row.quantity" :disabled="rowDisabled(row, group) || Number(row.order_required) <= 0" :aria-label="`选择${row.part_name}丝印`" @change="(fabric?.members || [{ row, group }]).forEach(m => selectPrintPiece(m.row, ($event.target as HTMLInputElement).checked, m.group.factories))" />
          <ElPopover v-else-if="fabric && fabric.members.length > 1 && column.key === 'quantity'" trigger="click" placement="bottom" :width="285">
            <template #reference><ElButton link :disabled="rowDisabled(row, group) || internalPart(row, group.context)" :aria-label="row.part_name + '各色计划数量'">{{ number(fabric.quantity) }} {{ rowUnit(row) }}</ElButton></template>
            <div class="fabric-plan-quantities"><label v-for="m in fabric.members" :key="m.group.id">
              <span>{{ m.group.product?.product_color_display }}</span><ElInput :model-value="m.row.quantity" inputmode="numeric"
                :aria-label="m.group.product?.product_color_display + '计划数量'" :disabled="rowDisabled(row, group) || internalPart(row, group.context)"
                @update:model-value="changeQuantity(m.row, $event, m.group.context)"><template #suffix>{{ rowUnit(m.row) }}</template></ElInput>
            </label></div>
          </ElPopover>
          <ElInput v-else-if="column.key === 'quantity'" :model-value="row.quantity" @update:model-value="changeQuantity(row, $event, group.context)" :aria-label="`${row.part_name}外发${rowUnit(row)}数`" inputmode="numeric" :disabled="rowDisabled(row, group) || internalPart(row, group.context)" :placeholder="planMode || Number(row.max_quantity) ? '0' : '暂无可发'"><template #suffix>{{ rowUnit(row) }}</template></ElInput>
          <ElSelect v-else-if="column.key === 'factory'" :model-value="row.factoryId" @update:model-value="(v: string) => (fabric?.members || [{ row, group }]).forEach(m => selectPartFactory(m.row, v, m.group.context))" :aria-label="`${row.part_name}加工厂`" :disabled="rowDisabled(row, group) || (printPieces && !row.quantity)" filterable clearable placeholder="选择加工厂" no-data-text="该工艺暂无加工厂，请先添加加工厂并关联该工艺"><ElOption v-for="factory in group.factories" :key="factory.id" :label="factory.name" :value="factory.id" /></ElSelect>
          <ElDatePicker v-else-if="column.key === 'return_date'" :model-value="printPieces && !row.quantity ? '' : lineDate(row)" @update:model-value="(v: string | null) => (fabric?.rows || [row]).forEach(item => item.returnDate = v || '')"
            :aria-label="row.part_name + '预计回货日期'" :disabled="rowDisabled(row, group) || (printPieces && !row.quantity)" type="date" format="YYYY-MM-DD" value-format="YYYY-MM-DD" placeholder="选择日期" />
          <template v-else-if="column.key === 'unit_area_sqm'">{{ formatOutsourcingMoney(outsourcingLineArea(row.quantity, row.unit_area_sqm), '—') }}㎡</template>
          <ElSelect v-else-if="column.key === 'price_unit'" v-model="row.priceUnit" :aria-label="`${row.part_name}计价方式`" :disabled="rowDisabled(row, group)"><ElOption label="按㎡" value="SQUARE_METER" /><ElOption label="按支" value="PIECE" /></ElSelect>
          <ElInput v-else-if="column.key === 'unit_price'" class="line-price" @keydown.enter="focusNextPrice" :model-value="row.unitPrice" @update:model-value="(v: string) => (fabric?.rows || [row]).forEach(item => item.unitPrice = v)" :aria-label="`${row.part_name}加工单价`" :disabled="rowDisabled(row, group) || (printPieces && !row.quantity)" inputmode="decimal" placeholder="填写单价"><template #suffix>元/{{ row.priceUnit === 'SQUARE_METER' ? '㎡' : rowUnit(row) }}</template></ElInput>
          <template v-else-if="fabric && column.key === 'planned_amount'">{{ fabric.quantity && !internalPart(row, group.context) ? formatOutsourcingMoney(fabric.amount) : '—' }}</template>
          <template v-else-if="column.key === 'planned_amount'">{{ row.quantity.trim() && !internalPart(row, group.context) ? formatOutsourcingMoney(outsourcingLineAmount(row.quantity, row.unitPrice, row.priceUnit, row.unit_area_sqm)) : '—' }}</template>
          <b v-else-if="fabric && column.key === 'max_quantity'" class="brand">{{ number(sumPowderCounts(fabric.rows.map(item => item.max_quantity))) }}</b>
          <b v-else-if="column.key === 'max_quantity'" :class="Number(row.max_quantity) ? 'brand' : 'muted'">{{ number(row.max_quantity) }}</b>
          <span v-else-if="fabric && fabric.members.length > 1 && column.key === 'purchase_reference'" class="purchase-reference"
            :title="fabric.members.map(m => m.group.product?.product_color_display + ' · ' + (m.row.purchase_reference?.conversion_note || '暂无采购入库参考数据')).join('\n')">
            <b>{{ number(sumPowderCounts(fabric.rows.map(item => item.purchase_reference?.unit === '套' ? item.purchase_reference.quantity : null))) }}</b>
          </span>
          <span v-else-if="column.key === 'purchase_reference'" class="purchase-reference" :title="row.purchase_reference?.conversion_note || '暂无采购入库参考数据'">
            <b>{{ number(row.purchase_reference?.quantity) }}</b>
          </span>
          <b v-else-if="column.key === 'roots'" :class="tubeRoots(row.quantity, row.pieces_per_bar) === null ? 'brand' : ''">{{ rootsText(row) }}</b>
          <template v-else-if="column.key === 'meters'">{{ metersText(row) }}</template>
          <template v-else-if="column.key === 'unit'">{{ rowUnit(row) }}</template>
          <template v-else-if="mixedBomFormats && !group.context?.part_flow && column.sourceField">{{ legacySourceText(row, column.sourceField) }}</template>
          <span v-else-if="sewingPlan && fabric && column.key === 'specification'" class="cell-text" :title="fabric.specification">{{ fabric.specification }}</span>
          <ComponentSourceMaterials v-else-if="column.sourceField" :sources="sewingPlan && fabric ? fabric.sources : row.component_source_materials" :field="column.sourceField" />
          <template v-else-if="column.key === 'part_name'">
            <input v-if="sewingPlan" type="checkbox" class="sewing-part-check" :aria-label="`选择${row.part_name}车缝`"
              :checked="(fabric?.quantity ?? Number(row.quantity)) > 0" :disabled="rowDisabled(row, group) || !(fabric?.demand ?? Number(row.order_required))"
              @change="(fabric?.members || [{ row, group }]).forEach(m => selectSewingPart(m.row, ($event.target as HTMLInputElement).checked, m.group.context))" />
            <ProcessingMaterialDetails :materials="fabric?.materials || row" :alternatives="fabric?.rows"><span class="cell-text">{{ row.part_name }}</span></ProcessingMaterialDetails>
          </template>
          <span v-else class="cell-text" :title="cellText(row, column.key)">{{ cellText(row, column.key) }}</span>
        </td></tr>
        <tr v-if="!group.loadError && combined && !group.rows.length"><td>{{ group.label }}</td><td :colspan="columns.length - 1" class="empty-cell">{{ !group.context ? '正在加载 BOM…' : group.context.blockers.join('；') || '暂无可外发部位' }}</td></tr>
        <tr v-if="!group.loadError && !combined && !rows.length"><td :colspan="columns.length" class="empty-cell">{{ emptyMessage }}</td></tr>
      </tbody></table></div>
      <div v-if="!combined && materialRows.length" v-show="activeMaterial === 'hardware'" id="hardware-items" class="tube-table-wrap" :class="{ 'is-empty': !materialRows.length }">
        <table class="tube-table hardware-table" :aria-label="`附带${materialName}明细`">
          <thead><tr><th>{{ materialName }}名称</th><th>材质</th><th>规格</th><th>颜色</th><th class="num">原提交数量</th><th>加工厂</th><th>来源仓库 / 库区</th></tr></thead>
          <tbody><tr v-for="row in materialRows" :key="row.bom_line_id">
            <td><ProcessingMaterialDetails :materials="{ input_material_selection_snapshot: row.material_selection_snapshot }">{{ row.name }}</ProcessingMaterialDetails><span v-if="row.external_supply">（外供）</span></td><td>{{ row.material || '—' }}</td><td>{{ materialSpecificationValue(row) }}</td><td>{{ row.color || '—' }}</td>
            <td v-if="row.external_supply" colspan="3">—</td>
            <template v-else><td class="num">{{ materialNumber(row.quantity) }} {{ row.unit }}</td><td>{{ factoryName(row.factoryId) }}</td><td>{{ materialZoneName(row) }}</td></template>
          </tr></tbody>
        </table>
      </div>
    </section>
    <footer class="footer-bar">
      <div class="plan-summary">{{ sewingEntry && (combined || (planMode && context?.sewing_inputs)) ? '本单车缝计划' : '本单计划外发' }} <strong>{{ totalText }}</strong><span v-if="!cutting"> · 喷塑总面积 <strong>{{ formatOutsourcingMoney(totalArea, '—') }}</strong> ㎡</span><span v-if="feesDeferred" class="planned-amount"> · 加工费暂缓</span><span v-else class="planned-amount"> · 计划加工金额 <strong>{{ formatOutsourcingMoney(plannedAmount) }}</strong> 元</span><small v-if="!printEntry">{{ planMode ? '计划默认取BOM数量，可手填；进度仍按BOM计算。保存总单不预留库存，实际发出时才交接或扣库。' : '保存后预留数量，实物尚未发出；确认发出时才交接或扣库。' }}</small></div>
      <ElInput v-model="remark" class="dispatch-remark" aria-label="外发备注" :disabled="locked || !canCreate" type="textarea" :rows="2" :maxlength="2000" resize="none" placeholder="外发备注（选填）" />
      <div class="footer-actions">
        <ElButton :disabled="saving" @click="router.push({ name: 'workshop-outsourcing' })">返回</ElButton>
        <ElButton :disabled="locked" @click="clearRows">重填</ElButton>
        <ElButton type="primary" :loading="saving" :disabled="storageError || (!pending && (locked || !canCreate))" @click="pending ? save() : checkDispatch()">{{ pending ? '核对本次提交' : printEntry ? '保存丝印外发单' : sewingEntry ? '保存车缝外发单' : '保存委外加工单' }}</ElButton>
      </div>
    </footer>
  </section>
  <AppWindowDialog v-model="pieceDialogOpen" modal-class="tube-outsourcing-dialog" title="选择丝印裁片" :width="560">
    <p class="print-piece-scope">已选 {{ selectedProductIds.length }} 份 BOM，同一裁片勾选一次即可。</p>
    <div class="tube-table-wrap"><table class="tube-table print-piece-table">
      <thead><tr><th>裁片</th><th>所属部位</th></tr></thead>
      <tbody><tr v-for="part in printChoiceParts" :key="part.parent">
        <td><div class="print-piece-options">
          <label v-for="choice in part.choices" :key="choice.key"><input type="checkbox" :aria-label="[part.parent, choice.label].filter(Boolean).join(' · ')"
            :checked="pieceChanges.get(choice.key) ?? choice.entries.every(({ row }) => !!row.quantity)"
            :indeterminate="!pieceChanges.has(choice.key) && choice.entries.some(({ row }) => !!row.quantity) && choice.entries.some(({ row }) => !row.quantity)"
            @change="pieceChanges.set(choice.key, ($event.target as HTMLInputElement).checked)" /> {{ choice.label }}
            <small v-if="choice.bomCount < selectedProductIds.length" class="muted">（{{ choice.bomCount }}/{{ selectedProductIds.length }} 份 BOM）</small>
          </label>
        </div></td>
        <td>{{ part.parent || '—' }}</td>
      </tr></tbody>
    </table></div>
    <template #footer><ElButton @click="pieceDialogOpen = false">取消</ElButton><ElButton type="primary" @click="applyPrintPieces">确定</ElButton></template>
  </AppWindowDialog>
  <AppWindowDialog :model-value="dialog === 'removeProducts'" @update:model-value="dialog = ''" title="移除已填写的产品" :width="540">
    <p>移除后会清空该产品的计划数量、加工厂、单价和预计回货日期，其他产品保留。</p>
    <template #footer><ElButton @click="dialog = ''">保留</ElButton><ElButton type="primary" @click="applyProductSelection(proposedProductIds)">确认移除</ElButton></template>
  </AppWindowDialog>
  <AppWindowDialog :model-value="dialog === 'change'" @update:model-value="dialog = ''; pendingChange = null" modal-class="tube-outsourcing-dialog" title="更换来源信息" :width="700"><p>更换后将清空当前填写的{{ categoryName }}数量和加工厂，并重新核对{{ planMode ? 'BOM' : '材料及额度' }}。</p><p>更换生产任务单后，默认选中新任务的全部可选产品。本次尚未保存，不会改变库存。</p><template #footer><ElButton @click="dialog = ''; pendingChange = null">保留当前填写</ElButton><ElButton type="primary" @click="applyChange">确认更换</ElButton></template></AppWindowDialog>
  <AppWindowDialog :model-value="dialog === 'confirm'" @update:model-value="dialog = ''" modal-class="tube-outsourcing-dialog" :title="`核对并保存${orderName}`" width="80vw" :show-close="!saving" :close-on-click-modal="!saving" :close-on-press-escape="!saving"><div class="info-grid"><div class="info-cell"><span>生产任务单</span><b>{{ task?.task_number }}</b></div><div class="info-cell"><span>产品</span><b>{{ combined ? preparedGroups.map(group => group.label).join('、') : product?.label }}</b></div><div v-if="!planMode" class="info-cell"><span>材料来源</span><b>{{ labels[source] }}</b></div></div>
    <div v-if="powderPlan" class="tube-table-wrap"><table class="tube-table confirm-table" :style="{ minWidth: powderWidth + 'px' }">
      <colgroup><col v-for="column in powderColumns" :key="column.key" :style="{ width: column.width + 'px' }" /></colgroup>
      <thead><tr><th v-for="column in powderColumns" :key="column.key" :class="{ num: column.num }">{{ column.label }}</th></tr></thead>
      <tbody><tr v-for="g in powderGroups.filter(g => g.total > 0)" :key="g.first.group.id + g.first.row.component_identity">
        <td v-for="column in powderColumns" :key="column.key" :class="{ num: column.num }">
          <ProcessingMaterialDetails v-if="column.key === 'part_name'" :materials="g.first.row" :alternatives="g.rows">{{ powderCellText(g, column.key) }}</ProcessingMaterialDetails>
          <template v-else>{{ powderCellText(g, column.key) }}</template>
        </td>
      </tr></tbody></table></div>
    <div v-else-if="combined" class="tube-table-wrap"><table class="tube-table confirm-table" :class="{ 'single-print-piece': singlePrintPiece }"><thead><tr><th>产品及颜色</th><th v-if="printEntry">所属部位</th><th>{{ printEntry ? '裁片' : '部位' }}</th><th v-if="!cutting">喷塑颜色</th><th>加工厂</th><th>预计回货日期</th><th>计划数量</th><th v-if="!cutting">喷塑面积</th><th>加工单价</th></tr></thead>
      <tbody v-for="group in confirmGroups" :key="group.id" class="product-lines"><tr v-for="{ row, fabric } in group.lines" :key="row.component_identity">
        <td><div v-if="fabric" class="fabric-confirm-product">
          <span class="cell-text" :title="fabric.productLabel">{{ fabric.productLabel }}</span>
          <FabricPlanColors :colors="fabric.colors" label="产品颜色" :unit="rowUnit(row)" />
        </div><template v-else>{{ group.label }}</template></td>
        <td v-if="printEntry">{{ row.parent_name || '—' }}</td>
        <td><ProcessingMaterialDetails v-if="fabric" :materials="fabric.materials" :alternatives="fabric.rows">{{ row.part_name }}</ProcessingMaterialDetails><template v-else>{{ row.part_name }}</template></td>
        <td v-if="!cutting">{{ tubeMaterialColumn(row, 'spray_color') }}</td>
        <td>{{ group.factories.find(item => item.id === row.factoryId)?.name }}</td><td>{{ lineDate(row) }}</td><td>{{ fabric ? number(fabric.quantity) : row.quantity }} {{ rowUnit(row) }}</td>
        <td v-if="!cutting">{{ formatOutsourcingMoney(outsourcingLineArea(row.quantity, row.unit_area_sqm), '—') }} ㎡</td><td>{{ row.unitPrice }} 元/{{ row.priceUnit === 'SQUARE_METER' ? '㎡' : rowUnit(row) }}</td>
      </tr></tbody></table></div>
    <div v-else class="tube-table-wrap"><table v-if="partFlow" class="tube-table confirm-table" :style="{ minWidth: `${partConfirmWidth}px` }">
      <colgroup><col v-for="column in partConfirmColumns" :key="column.key" :style="{ width: `${column.width}px` }" /></colgroup>
      <thead><tr><th v-for="column in partConfirmColumns" :key="column.key" :class="{ num: column.num }">{{ column.label }}</th></tr></thead>
      <tbody><tr v-for="row in entered" :key="row.component_identity"><td v-for="column in partConfirmColumns" :key="column.key" :class="{ num: column.num }">
        <ProcessingMaterialDetails v-if="column.key === 'part_name'" :materials="row">{{ row.part_name }}</ProcessingMaterialDetails>
        <ComponentSourceMaterials v-else-if="column.sourceField" :sources="row.component_source_materials" :field="column.sourceField" />
        <template v-else-if="column.key === 'factory'">{{ factoryName(row.factoryId) }}</template>
        <template v-else-if="column.key === 'return_date'">{{ lineDate(row) }}</template>
        <template v-else-if="column.key === 'quantity'">{{ number(row.quantity) }} {{ rowUnit(row) }}</template>
        <template v-else-if="column.key === 'unit_price'">{{ formatOutsourcingMoney(row.unitPrice) }} 元/{{ row.priceUnit === 'SQUARE_METER' ? '㎡' : rowUnit(row) }}</template>
        <template v-else-if="column.key === 'planned_amount'">{{ internalPart(row) ? '—' : formatOutsourcingMoney(outsourcingLineAmount(row.quantity, row.unitPrice, row.priceUnit, row.unit_area_sqm)) }}</template>
        <span v-else :title="cellText(row, column.key)">{{ cellText(row, column.key) }}</span>
      </td></tr></tbody>
    </table><table v-else class="tube-table confirm-table"><colgroup><col style="width:160px" /><col style="width:100px" /><template v-if="!cutting"><col style="width:90px" /><col style="width:90px" /><col style="width:110px" /></template><col style="width:200px" /><col v-if="planMode" style="width:150px" /><col style="width:160px" /><template v-if="!cutting"><col style="width:150px" /><col style="width:100px" /></template><template v-if="!feesDeferred"><col style="width:150px" /><col style="width:150px" /></template><template v-if="!planMode && source === 'RAW_PIPE'"><col style="width:150px" /><col style="width:170px" /></template></colgroup><thead><tr><th>部位</th><th>材质</th><template v-if="!cutting"><th>形状</th><th>厚度 mm</th><th>喷塑颜色</th></template><th>加工厂</th><th v-if="planMode">预计回货日期</th><th class="num">{{ planMode ? '计划委外' : '本次外发' }}（{{ quantityUnit }}）</th><template v-if="!cutting"><th class="num">喷塑面积（㎡）</th><th>计价方式</th></template><template v-if="!feesDeferred"><th class="num">加工单价</th><th class="num">计划金额（元）</th></template><template v-if="!planMode && source === 'RAW_PIPE'"><th class="num">{{ planMode ? '折合' : '扣除' }}（根）</th><th class="num">{{ planMode ? '折合' : '扣除' }}（米）</th></template></tr></thead><tbody><tr v-for="row in entered" :key="row.component_identity"><td><ProcessingMaterialDetails :materials="row">{{ row.part_name }}</ProcessingMaterialDetails></td><td><span :title="cutting ? row.fabric_material : row.material">{{ (cutting ? row.fabric_material : row.material) || '—' }}</span></td><template v-if="!cutting"><td>{{ tubeMaterialColumn(row, 'shape') }}</td><td>{{ tubeMaterialColumn(row, 'thickness') }}</td><td>{{ tubeMaterialColumn(row, 'spray_color') }}</td></template><td>{{ factoryName(row.factoryId) }}</td><td v-if="planMode">{{ lineDate(row) }}</td><td class="num">{{ number(row.quantity) }}</td><template v-if="!cutting"><td class="num">{{ formatOutsourcingMoney(outsourcingLineArea(row.quantity, row.unit_area_sqm), '—') }}</td><td>{{ row.priceUnit === 'SQUARE_METER' ? '按㎡' : '按支' }}</td></template><template v-if="!feesDeferred"><td class="num">{{ formatOutsourcingMoney(row.unitPrice) }} 元/{{ row.priceUnit === 'SQUARE_METER' ? '㎡' : rowUnit(row) }}</td><td class="num">{{ formatOutsourcingMoney(outsourcingLineAmount(row.quantity, row.unitPrice, row.priceUnit, row.unit_area_sqm)) }}</td></template><template v-if="!planMode && source === 'RAW_PIPE'"><td class="num">{{ rootsText(row) }}</td><td class="num">{{ metersText(row) }}</td></template></tr></tbody></table></div>
    <p v-if="combined">共 {{ preparedGroups.length }} 个产品，计划外发 {{ totalText }}。</p>
    <p v-else>本次 {{ entered.length }} {{ printPieces ? '种裁片' : '个部位' }}、{{ factoryCount }} 家加工厂，共 <b>{{ totalText }}</b><template v-if="!cutting">，喷塑总面积 <b>{{ formatOutsourcingMoney(totalArea, '—') }} ㎡</b></template>。<template v-if="feesDeferred">加工费暂缓。</template><template v-else>计划加工金额 <b>{{ formatOutsourcingMoney(plannedAmount) }} 元</b>。</template><template v-if="!printPieces">每个部位只对应一家加工厂。</template><template v-if="partFlow">加工费按实际回货数量计算。</template></p><div class="notice">{{ planMode ? '保存后建立委外总单，计划量不等于实际发出数量。' : '保存后预留上述数量，实物尚未发出；请在外发单详情确认发出。' }}<br />{{ planMode ? '后续可分次外发、独立分次入库，回货不选择外发批次。' : '本单所有部位、所有厂家须统一一次登记回货并结束。' }}</div><template #footer><ElButton :disabled="saving" @click="dialog = ''">返回检查</ElButton><ElButton type="primary" :loading="saving" @click="save">{{ pending ? '核对本次提交' : '确认保存' }}</ElButton></template>
  </AppWindowDialog>
</template>

<style scoped>
.sewing-part-check { margin: 0 6px 0 0; vertical-align: middle; }
.print-piece-options { display: flex; flex-wrap: wrap; gap: 6px 16px; }
.print-piece-options label { cursor: pointer; white-space: normal; }
.fabric-confirm-product { display: flex; align-items: center; gap: 6px; }
.fabric-confirm-product .cell-text { min-width: 0; }
.fabric-confirm-product :deep(.plan-colors) { flex: none; max-width: 60%; }
.fabric-plan-quantities { display: grid; gap: 8px; }
.fabric-plan-quantities label { display: grid; grid-template-columns: 1fr 100px; align-items: center; gap: 10px; }
</style>
