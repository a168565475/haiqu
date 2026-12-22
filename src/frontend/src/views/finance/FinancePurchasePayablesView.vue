<script setup lang="ts">
import { computed, h, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import axios from 'axios'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { TableInstance } from 'element-plus'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import HistoricalPayablesPanel from './HistoricalPayablesPanel.vue'
import ManualPayablesPanel from './ManualPayablesPanel.vue'
import OpeningAndAdjustmentsPanel from './OpeningAndAdjustmentsPanel.vue'
import PayableAdjustmentDialog from './PayableAdjustmentDialog.vue'
import PayableReconciliation from './PayableReconciliation.vue'
import { useAuthStore } from '@/stores/auth'
import { materialAttributeFields } from '@/utils/materialAttributes'
import { scaledProduct } from '@/views/procurement/purchaseAmounts'
import { purchaseMaterialName, purchaseMaterialSpecification } from '@/views/procurement/purchaseMaterialDisplay'
import { displayCents } from './statementAmounts'
import {
  confirmPurchasePayable,
  fetchPurchasePayable,
  fetchPurchasePayableLines,
  fetchPurchasePayableFilterOptions,
  priceLegacyPurchasePackage,
  updatePurchasePayablePricing,
} from '@/api/financePurchasePayables'
import type {
  LegacyPackagePricingInput,
  PurchasePayable,
  PurchasePayableLine,
  PurchasePayablePricingInput,
  PurchasePayableLineQuery,
  PurchasePayableStatus,
  PurchasePayableListLine,
  PurchasePayableFilterOptions,
  PayableListPackageComponent,
  PayableQuantityReview,
  PayableSettlementChoice,
} from '@/types/financePurchasePayables'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const sources = { warehouse: '仓库收货', manual: '手录记录', opening: '期初与调账', historical: '历史货款' } as const
const source = ref<keyof typeof sources>('warehouse')
const manualPanel = ref<InstanceType<typeof ManualPayablesPanel>>()
const openingPanel = ref<InstanceType<typeof OpeningAndAdjustmentsPanel>>()
const adjustmentOpen = ref(false)
const manualSearchDraft = ref('')
const manualSearchApplied = ref('')
const openingSearchDraft = ref('')
const openingSearchApplied = ref('')
const openingSubTab = ref<'opening' | 'adjustment'>('opening')
const historicalSearchDraft = ref('')
const historicalSearchApplied = ref('')
watch(() => [route.query.source, route.query.manual_id, route.query.payable_id] as const, ([requested, manualId, payableId]) => {
  if (typeof payableId === 'string') source.value = 'warehouse'
  else if (typeof manualId === 'string' || requested === 'manual') source.value = 'manual'
  else if (requested === 'opening') source.value = 'opening'
  else source.value = requested === 'historical' ? 'historical' : 'warehouse'
}, { immediate: true })
const warehouseMode = computed(() => source.value === 'warehouse')
const reconciliationId = ref('')
const can = (action: 'view' | 'add' | 'change' | 'confirm') => auth.user?.is_superuser === true || auth.hasPermission(`finance.${action}_purchasepayable`)
const rows = ref<PurchasePayableListLine[]>([])
const total = ref(0)
const page = ref(1)
const loading = ref(false)
const loaded = ref(false)
const listError = ref('')
const search = ref('')
const status = ref<PurchasePayableStatus>('WAITING_PRICE')
const statusCounts = ref<Partial<Record<PurchasePayableStatus, number>>>({})
const supplier = ref('')
const dates = ref<[string, string] | null>(null)
const suppliers = ref<PurchasePayableFilterOptions['suppliers']>([])
const materialSections = ref<PurchasePayableFilterOptions['material_sections']>([])
const materialSection = ref<PurchasePayableLineQuery['material_section']>()
const optionsError = ref('')
const applied = reactive<Omit<PurchasePayableLineQuery, 'page' | 'page_size' | 'material_section' | 'status'>>({})
const filtered = computed(() => !!(materialSection.value || applied.q || applied.supplier_id
  || applied.inbound_date_from || applied.inbound_date_to))
const statusLabels: Record<PurchasePayableStatus, string> = {
  WAITING_PRICE: '待核对',
  WAITING_FINANCE_CONFIRM: '待财务确认',
  WAITING_PAYMENT: '待付款',
  PARTIALLY_PAID: '部分已付',
  PAID: '已结清',
  VOID: '已作废',
}
const allStatusTabs: PurchasePayableStatus[] = [
  'WAITING_PRICE', 'WAITING_FINANCE_CONFIRM', 'WAITING_PAYMENT', 'PARTIALLY_PAID', 'PAID', 'VOID',
]

function hasSettlementQuantity(line: PurchasePayableLine) {
  if (line.package) return Number(line.package.order_quantity) > 0
  return Number(line.quantity_review ? line.quantity_review.accepted_option : line.settlement_quantity) > 0
}
const lineMaterial = (line: PurchasePayable['lines'][number]) => line.part_name || line.part_name_snapshot || line.material || line.material_snapshot || '—'
const lineSpecification = (line: PurchasePayable['lines'][number]) => line.specification || line.specification_snapshot || '—'
const lineUnit = (line: PurchasePayable['lines'][number]) => line.accepted_unit || line.source_unit_text_snapshot || line.price_unit_text || '—'
const lineCurrency = (line: PurchasePayable['lines'][number]) => line.currency_code || line.currency_code_snapshot
const unitText = (value: string | null | undefined) => ['KG', '千克', '公斤'].includes((value || '').toUpperCase()) ? 'KG' : value || '—'
const numberText = (value: string | null | undefined) => value == null
  ? '—'
  : value.replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '')
const quantityText = (value: string | null | undefined, unit: string | null | undefined) => value == null ? '—' : `${numberText(value)} ${unitText(unit)}`
const priceUnit = (line: PurchasePayableLine) => line.price_unit_text || line.price_unit || line.source_unit_text_snapshot || line.accepted_unit
const receivedQuantity = (line: PurchasePayableLine) => line.quantity_review ? line.quantity_review.received_quantity : line.received_quantity
const receivingUnit = (line: PurchasePayableLine) => line.quantity_review ? line.quantity_review.receipt_unit : lineUnit(line)
const basisLabel = { MATCHED: '数量一致', ORDER: '按订单', ACCEPTED: '按合格实收', AGREED: '按双方约定' }

function rowsForPayableLine(row: PurchasePayableListLine, fullPackage = false) {
  const summary = row.package_summary
  const members = fullPackage ? summary?.full_components ?? summary?.components : summary?.components
  const components = members?.length ? members : [null]
  return components.map(component => {
    const material = component
      ? component.purchase_material ?? { part_name: component.name, specification: component.specification, color: component.color }
      : row.purchase_material ?? { part_name: lineMaterial(row), specification: lineSpecification(row), material: row.material }
    return {
      ...row,
      component,
      listKey: component ? `${row.line_id}:${component.id}` : row.line_id,
      showsPackagePrice: !component || component.id === summary?.anchor_component_id,
      displayName: !component && summary ? summary.name : purchaseMaterialName(material, component?.name || lineMaterial(row)),
      displaySpecification: purchaseMaterialSpecification(material),
      displayColor: (component ? component.color : row.color) || '—',
      specificationAttributes: materialAttributeFields(material),
    }
  })
}
const tableRows = computed(() => rows.value.flatMap(row => rowsForPayableLine(row)))
type PayableTableRow = ReturnType<typeof rowsForPayableLine>[number]
type SelectionRow = PayableTableRow & { pricingRowSpan: number }
const listTable = ref<TableInstance>()
const multiSelect = ref(false)
const selectedRows = ref<PayableTableRow[]>([])
const selectionDialog = ref(false)
const openedRows = ref<SelectionRow[]>([])
type PricingLine = PurchasePayablePricingInput['lines'][number]
type PricingFields = PricingLine & Pick<PurchasePayablePricingInput, 'short_delivery_reference'>
type PricingDraft = PricingFields & { defaultUnitPrice: string }
type SelectionAmount = { cents: bigint; currency: string; reference: boolean }
const selectionRecords = ref<Record<string, PurchasePayable>>({})
const selectionDrafts = ref<Record<string, PricingDraft>>({})
const selectionErrors = ref<string[]>([])
const selectionLoading = ref(false)
const selectionSaving = ref(false)
let selectionRequest: AbortController | undefined
const selectionRows = computed(() => openedRows.value.map((row, index) => {
  const pricingLine = row.legacy_package ? undefined : selectionRecords.value[row.payable_id]?.lines.find(line => line.line_id === row.line_id)
  return {
    ...row, pricingLine, inputNumber: index + 1, displayedAmount: selectionAmount(row, pricingLine ?? row),
    settlementOptions: settlementOptions(row, pricingLine), draft: selectionDrafts.value[row.listKey],
  }
}))
const selectionSupplierGroups = computed(() => {
  const groups = new Map<string, { name: string; rows: typeof selectionRows.value }>()
  for (const row of selectionRows.value) {
    const name = row.supplier_name || '未指定供应商'
    const key = row.supplier_id ? `id:${row.supplier_id}` : `name:${name}`
    const group = groups.get(key)
    if (group) group.rows.push(row)
    else groups.set(key, { name, rows: [row] })
  }
  return [...groups].map(([key, group]) => ({
    key, ...group, ...supplierTotals(group.rows.filter(row => row.pricingRowSpan).map(row => row.displayedAmount)),
  }))
})
const selectionDocuments = computed(() => Object.values(selectionRecords.value).filter(payable =>
  openedRows.value.some(row => row.payable_id === payable.id && !row.legacy_package)
  && ((can('change') && payable.can_price) || (can('confirm') && payable.status === 'WAITING_FINANCE_CONFIRM')),
))
const selectionNeedsReview = computed(() => selectionRows.value.some(row =>
  row.draft && (row.legacy_package || selectionRecords.value[row.payable_id]?.status === 'WAITING_PRICE'),
))
const selectionHasChanges = computed(() => selectionDocuments.value.some(payable =>
  payable.can_price && selectionDocumentDirty(payable),
) || selectionRows.value.some(row => row.legacy_package && row.draft && hasLegacyPriceChanges(row.draft)))
const selectionAwaitingConfirmation = computed(() => selectionDocuments.value.filter(payable =>
  can('confirm') && payable.status === 'WAITING_FINANCE_CONFIRM' && !payable.can_sync_packages,
))
const confirmableSelection = computed(() => selectionAwaitingConfirmation.value.filter(payable =>
  payable.can_confirm && !selectionDocumentDirty(payable),
))

function cancelMultiSelect() {
  if (!multiSelect.value) return
  listTable.value?.clearSelection()
  multiSelect.value = false
}

function togglePayableRowSelection(row: PayableTableRow) {
  if (multiSelect.value && !loading.value) listTable.value?.toggleRowSelection(row)
}

function groupSelection(rows: PayableTableRow[]): SelectionRow[] {
  const groups = new Map<string, PayableTableRow[]>()
  rows.sort((first, second) => first.supplier_name.localeCompare(second.supplier_name, 'zh-CN'))
  for (const row of rows) {
    const anchor = row.package_summary?.anchor_component_id
    const key = anchor ? `${row.legacy_package ? 'legacy' : 'package'}:${anchor}` : row.listKey
    if (!groups.has(key)) groups.set(key, anchor ? rowsForPayableLine(row, true) : [row])
  }
  return [...groups.values()].flatMap(group => group.map((row, index) => ({
    ...row, pricingRowSpan: index === 0 ? group.length : 0,
  })))
}

function editableLegacyPackage(row: SelectionRow) {
  const summary = row.package_summary
  return row.legacy_package && summary?.order_quantity && summary.legacy_pricing
    && summary.legacy_pricing.state !== 'NEEDS_REVIEW'
}

function spanSelectionPricing({ row, column }: { row: SelectionRow; column: { property?: string } }): [number, number] | undefined {
  if (!['settlement_basis', 'reference_unit_price', 'amount', 'unit_price'].includes(column.property ?? '')) return
  return row.pricingRowSpan ? [row.pricingRowSpan, 1] : [0, 0]
}

function handleMultiSelect() {
  if (!multiSelect.value) {
    multiSelect.value = true
    return
  }
  if (!selectedRows.value.length) return
  const selectedKeys = new Set(selectedRows.value.map(row => row.listKey))
  const chosen = tableRows.value.filter(row => selectedKeys.has(row.listKey))
  cancelMultiSelect()
  void openSelection(chosen)
}

async function openSelection(chosen: PayableTableRow[], payableId?: string) {
  selectionRequest?.abort()
  const request = new AbortController()
  selectionRequest = request
  openedRows.value = groupSelection(chosen)
  selectionRecords.value = {}
  selectionDrafts.value = {}
  selectionErrors.value = []
  selectionDialog.value = true
  selectionLoading.value = true
  try {
    if (payableId) {
      const query = { payable_id: payableId, page: 1, page_size: 100 }
      const first = await fetchPurchasePayableLines(query, request.signal)
      const lines = [...first.data]
      for (let page = 2; page <= first.meta.total_pages; page += 1) {
        lines.push(...(await fetchPurchasePayableLines({ ...query, page }, request.signal)).data)
      }
      if (request.signal.aborted) return
      openedRows.value = groupSelection(lines.flatMap(row => rowsForPayableLine(row)))
    }
    if (!(can('change') || can('confirm'))) return
    const payables = new Map(openedRows.value.filter(row => !row.legacy_package || editableLegacyPackage(row))
      .map(row => [row.payable_id, row.payable_number]))
    const entries = [...payables.entries()]
    const results = await Promise.allSettled(entries.map(([id]) => fetchPurchasePayable(id, request.signal)))
    if (request.signal.aborted) return
    results.forEach((result, index) => {
      if (result.status === 'fulfilled') applySelectionRecord(result.value)
      else selectionErrors.value.push(`${entries[index]![1]} 加载失败：${message(result.reason)}`)
    })
  } catch (error) {
    if (!request.signal.aborted) selectionErrors.value.push(message(error))
  } finally {
    if (selectionRequest === request) {
      selectionRequest = undefined
      selectionLoading.value = false
    }
  }
}

function applySelectionRecord(payable: PurchasePayable) {
  selectionRecords.value[payable.id] = payable
  for (const row of openedRows.value.filter(item => item.payable_id === payable.id && item.pricingRowSpan)) {
    if (row.legacy_package) {
      if (can('change') && payable.can_sync_packages && editableLegacyPackage(row)) {
        selectionDrafts.value[row.listKey] ??= pricingDraft({ line_id: row.line_id, unit_price: '', price_unit_text: '套' },
          selectionReferenceUnitPrice(row, row))
      }
      continue
    }
    const line = payable.lines.find(item => item.line_id === row.line_id)
    if (can('change') && payable.can_price && line && hasSettlementQuantity(line) && priceUnit(line)) {
      selectionDrafts.value[row.listKey] = pricingDraft(pricingLine(line), selectionReferenceUnitPrice(row, line))
    } else {
      delete selectionDrafts.value[row.listKey]
    }
  }
}

function applyLegacyPackagePrice(source: PurchasePayable, anchor: string, payable: PurchasePayable, sourceEtag: string) {
  source.etag = sourceEtag
  const line = payable.lines[0]!
  openedRows.value = openedRows.value.map(row => row.legacy_package && row.payable_id === source.id
    && row.package_summary?.anchor_component_id === anchor
    ? { ...row, legacy_package: false, payable_id: payable.id, payable_number: payable.number, status: payable.status,
        line_id: line.line_id, package: line.package, amount: line.amount, unit_price: line.unit_price }
    : row)
  applySelectionRecord(payable)
}

function beforeCloseSelection(done: () => void) {
  if (!selectionSaving.value) done()
}

const pricingDecimal = /^(?:\d{1,14}(?:\.\d{0,4})?|\.\d{1,4})$/

function isPositivePrice(price: string) {
  return pricingDecimal.test(price) && Number(price) > 0
}

function pricingDraft(fields: PricingFields, reference: string | null | undefined): PricingDraft {
  const referencePrice = reference ?? ''
  const defaultUnitPrice = numberText(fields.unit_price || (isPositivePrice(referencePrice) ? referencePrice : ''))
  return { ...fields, unit_price: defaultUnitPrice, defaultUnitPrice }
}

function draftUnitPrice(draft: PricingDraft) {
  return draft.unit_price.trim() || draft.defaultUnitPrice
}

function pricingChanged(draft: PricingDraft, previous: PricingFields) {
  return numberText(draftUnitPrice(draft)) !== numberText(previous.unit_price)
    || draft.settlement_basis !== previous.settlement_basis
    || numberText(draft.selection_quantity?.trim()) !== numberText(previous.selection_quantity)
    || draft.short_delivery_reference?.trim() !== previous.short_delivery_reference?.trim()
}

function hasLegacyPriceChanges(draft: PricingDraft) {
  return !!(draftUnitPrice(draft) || draft.settlement_basis || draft.short_delivery_reference?.trim())
}

function validPrice(price: string, name: string) {
  if (isPositivePrice(price)) return true
  ElMessage.warning(`${name}：请输入大于零且最多四位小数的核定单价。`)
  return false
}

async function saveSelection() {
  if (selectionLoading.value || selectionSaving.value || !selectionHasChanges.value) return
  const byPayable = new Map<string, PricingLine[]>()
  const shortReferences = new Map<string, string>()
  const legacyPackages: Array<{ row: SelectionRow; payload: LegacyPackagePricingInput }> = []
  for (const row of selectionRows.value) {
    const line = row.pricingLine
    const draft = row.draft
    if (!draft) continue
    const price = draftUnitPrice(draft)
    const quantity = draft.selection_quantity?.trim()
    if (row.legacy_package && row.package_summary && hasLegacyPriceChanges(draft)) {
      if (!validPrice(price, row.package_summary.name)) return
      if (draft.settlement_basis && (!quantity || !/^\d+$/.test(quantity))) {
        ElMessage.warning(`${row.package_summary.name}：请填写整数套数。`)
        return
      }
      legacyPackages.push({ row, payload: {
        package_anchor_id: row.package_summary.anchor_component_id,
        short_delivery_reference: draft.short_delivery_reference?.trim() || undefined,
        lines: [{ line_id: draft.line_id, unit_price: price, price_unit_text: '套',
          ...(draft.settlement_basis ? { settlement_basis: draft.settlement_basis, selection_quantity: quantity } : {}) }],
      } })
      continue
    }
    if (!line) continue
    const previous = pricingLine(line)
    const basisChanged = draft.settlement_basis !== previous.settlement_basis
      || numberText(quantity) !== numberText(previous.selection_quantity)
    if (!pricingChanged(draft, previous)) continue
    if (!validPrice(price, row.displayName)) return
    if (basisChanged && draft.settlement_basis && (!quantity || !pricingDecimal.test(quantity))) {
      ElMessage.warning(`${row.displayName}：请填写结算数量。`)
      return
    }
    const input = {
      line_id: draft.line_id, unit_price: price, price_unit_text: draft.price_unit_text,
      price_source: draft.price_source, price_remark: draft.price_remark,
      tax_mode: line.tax_mode, freight_mode: line.freight_mode,
      ...(basisChanged && draft.settlement_basis ? { settlement_basis: draft.settlement_basis, selection_quantity: quantity } : {}),
    }
    byPayable.set(row.payable_id, [...(byPayable.get(row.payable_id) ?? []), input])
    if (draft.short_delivery_reference !== undefined) shortReferences.set(row.payable_id, draft.short_delivery_reference.trim())
  }
  if (!byPayable.size && !legacyPackages.length) return

  selectionSaving.value = true
  selectionErrors.value = []
  const saved = new Set<string>()
  try {
    for (const { row, payload } of legacyPackages) {
      const source = selectionRecords.value[row.payable_id]!
      try {
        const result = await priceLegacyPurchasePackage(source.id, payload, source.etag)
        applyLegacyPackagePrice(source, payload.package_anchor_id, result.data, result.source_etag)
        saved.add(result.data.id)
      } catch (error) {
        selectionErrors.value.push(`${row.package_summary?.name} 保存失败：${message(error)}`)
      }
    }
    for (const [id, lines] of byPayable) {
      const payable = selectionRecords.value[id]!
      try {
        applySelectionRecord(await updatePurchasePayablePricing(id, {
          lines, tax_mode: payable.tax_mode, freight_mode: payable.freight_mode,
          short_delivery_reference: shortReferences.get(id),
        }, payable.etag))
        saved.add(id)
      } catch (error) {
        selectionErrors.value.push(`${payable.number} 保存失败：${message(error)}`)
      }
    }
    if (!selectionErrors.value.length) {
      const incomplete = [...saved].filter(id => selectionRecords.value[id]?.status === 'WAITING_PRICE').length
      if (incomplete) ElMessage.warning(`核对已保存，还有 ${incomplete} 张应付单的价格或结算量待核对。`)
      else ElMessage.success('核对已保存，待财务确认。')
    } else if (saved.size) {
      ElMessage.warning(`已保存 ${saved.size} 张应付单，请检查未保存的明细。`)
    }
    if (saved.size) await loadList()
  } finally {
    selectionSaving.value = false
  }
}

function selectionDocumentDirty(payable: PurchasePayable) {
  return selectionRows.value.some(row => row.payable_id === payable.id
    && row.draft && row.pricingLine && pricingChanged(row.draft, pricingLine(row.pricingLine)))
}

function confirmationSupplierList(payables: PurchasePayable[]) {
  const groups = new Map<string, { name: string; amounts: (SelectionAmount | null)[] }>()
  for (const payable of payables) {
    const name = payable.supplier_name || payable.supplier_name_snapshot || '未指定供应商'
    const key = payable.supplier ? `id:${payable.supplier.id}` : `name:${name}`
    const group = groups.get(key) ?? { name, amounts: [] }
    const currency = payable.currency_code || payable.currency_code_snapshot || ''
    const cents = scaledProduct(payable.amount ?? '', '1', 2)
    group.amounts.push(cents === null ? null : { cents, currency, reference: false })
    groups.set(key, group)
  }
  const suppliers = [...groups.values()].sort((first, second) => first.name.localeCompare(second.name, 'zh-CN'))
  return h('ul', { class: 'purchase-payable-confirm-suppliers' }, suppliers.map(group => {
    const { totals, pending } = supplierTotals(group.amounts)
    const amounts = totals.map(({ cents, currency }) => formatAmount(displayCents(cents), currency))
    if (pending) amounts.push(totals.length ? '部分金额待确认' : '金额待确认')
    return h('li', `${group.name}　${amounts.join(' / ')}`)
  }))
}

async function confirmSelection() {
  if (selectionLoading.value || selectionSaving.value) return
  const payables = confirmableSelection.value
  if (!payables.length) return
  try {
    await ElMessageBox.confirm(confirmationSupplierList(payables), '确认采购应付', { type: 'warning' })
  } catch {
    return
  }
  if (selectionSaving.value || !selectionDialog.value) return
  selectionSaving.value = true
  selectionErrors.value = []
  let confirmed = 0
  try {
    for (const payable of payables) {
      try {
        applySelectionRecord(await confirmPurchasePayable(payable.id, payable.etag))
        confirmed += 1
      } catch (error) {
        selectionErrors.value.push(`${payable.number} 确认失败：${message(error)}`)
      }
    }
    if (confirmed) {
      ElMessage.success(`已确认 ${confirmed} 张应付单。`)
      await loadList()
    }
  } finally {
    selectionSaving.value = false
  }
}

function basisText(row: PurchasePayableLine) {
  const review = row.quantity_review
  if (!review) return '—'
  if (row.package?.state === 'NEEDS_REVIEW') return '待核实'
  if (!review.quantity_known && !review.settlement_basis) return '待核实'
  return review.settlement_basis
    ? `${basisLabel[review.settlement_basis]} ${quantityText(review.selection_quantity, review.receipt_unit)}`
    : review.selection_required ? '待选择' : '—'
}

function selectionBasisText(row: SelectionRow, line?: PurchasePayableLine) {
  if (!row.legacy_package) return basisText(line ?? row)
  const pricing = row.package_summary?.legacy_pricing
  if (pricing?.state === 'READY') {
    return pricing.has_difference ? '待选择' : `按订单 ${quantityText(row.package_summary?.order_quantity, '套')}`
  }
  if (pricing?.can_close_short) return '待选择'
  if (pricing?.state === 'WAITING_QUALITY') return '待质检'
  if (pricing?.state === 'WAITING_COMPONENTS') return '待齐套'
  return '待核实'
}

function settlementOptions(row: SelectionRow, line?: PurchasePayableLine) {
  if (row.legacy_package) {
    const pricing = row.package_summary?.legacy_pricing
    if (!pricing || !(pricing.can_close_short || (pricing.state === 'READY' && pricing.has_difference))) return
    return {
      order_limit: row.package_summary?.order_quantity ?? null, accepted_option: null, receipt_unit: '套',
      canChooseOrder: pricing.state === 'READY', canChooseAccepted: false, needsReference: pricing.can_close_short,
    }
  }
  const review = line?.quantity_review
  const bundle = line?.package
  if (!review?.selection_required || !review.quantity_known || (bundle && !bundle.full_order_received && !bundle.can_close_short)) return
  return { ...review, canChooseOrder: !bundle || bundle.full_order_received, canChooseAccepted: !bundle, needsReference: !!bundle?.can_close_short }
}

function basisQuantity(review: Pick<PayableQuantityReview, 'order_limit' | 'accepted_option'>, basis: PayableSettlementChoice) {
  if (basis === 'ORDER') return review.order_limit
  return basis === 'ACCEPTED' ? review.accepted_option : ''
}

const listQuantityColumns = [
  { label: '退货数量', field: 'return_quantity' },
  { label: '合格数量', field: 'accepted_quantity' },
] as const
const containsPackages = computed(() => rows.value.some(row => row.package_summary))

function message(error: unknown) {
  if (axios.isAxiosError(error)) return error.response?.data?.error?.message || '请求未完成，请重试。'
  return error instanceof Error ? error.message : '请求失败，请重试。'
}

function formatAmount(value: string | null | undefined, currency: string | null | undefined) {
  if (value === null || value === undefined || value === '') return '待确认'
  const displayed = value.replace(/(\.\d{2}\d*?)0+$/, '$1')
  return `${displayed}${currency === 'CNY' ? ' 元' : currency ? ` ${currency}` : ''}`
}

function formatPackageAmount(value: string | null, row: PurchasePayableListLine, perSet = false) {
  if (value === null) return '待核实'
  const [integer = '', fraction] = (perSet ? numberText(value) : value).split('.')
  const amount = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (fraction ? `.${fraction}` : '')
  return `${formatAmount(amount, lineCurrency(row))}${perSet ? '/套' : ''}`
}

function listReferencePrice(row: PayableTableRow) {
  const summary = row.package_summary
  if (!summary) return formatAmount(row.reference_unit_price, lineCurrency(row))
  if (summary.reference_unit_price === null) return '待核实'
  if (!row.showsPackagePrice) return '已含套价'
  const price = formatPackageAmount(summary.reference_unit_price, row, true)
  return summary.order_quantity === null ? price : `${quantityText(summary.order_quantity, '套')} × ${price}`
}

function listPayableAmount(row: PayableTableRow) {
  if (!row.package_summary) return formatAmount(row.amount, lineCurrency(row))
  if (!row.showsPackagePrice) return '—'
  if (row.legacy_package || row.status === 'WAITING_PRICE') return '待核价'
  if (row.status === 'WAITING_FINANCE_CONFIRM') return '待确认'
  return formatPackageAmount(row.amount, row)
}

function formatUnitPrice(value: string | null | undefined, line: PurchasePayableLine, unit = priceUnit(line)) {
  if (value == null || value === '') return '待核价'
  return `${formatAmount(value, lineCurrency(line))}${unit ? `/${unitText(unit)}` : ''}`
}

function selectionReferenceUnitPrice(row: SelectionRow, line: PurchasePayableLine) {
  return row.package_summary ? row.package_summary.reference_unit_price : line.reference_unit_price
}

function selectionReferencePrice(row: SelectionRow, line: PurchasePayableLine) {
  return formatUnitPrice(selectionReferenceUnitPrice(row, line), line, row.package_summary ? '套' : undefined)
}

function selectionAmount(row: SelectionRow, line: PurchasePayableLine): SelectionAmount | null {
  const currency = lineCurrency(line) ?? ''
  if (!row.legacy_package && line.amount !== null) {
    const cents = scaledProduct(line.amount, '1', 2)
    return cents === null ? null : { cents, currency, reference: false }
  }
  const referencePrice = selectionReferenceUnitPrice(row, line)
  const cents = !row.legacy_package && (!row.package_summary || line.package?.state === 'READY')
    ? scaledProduct(line.settlement_quantity ?? '', line.unit_price ?? referencePrice ?? '', 2)
    : null
  const referenceTotal = cents ?? scaledProduct(row.package_summary?.reference_amount ?? '', '1', 2)
  return referenceTotal === null ? null : { cents: referenceTotal, currency, reference: true }
}

function selectionTotal(row: SelectionRow, line: PurchasePayableLine, amount: SelectionAmount | null) {
  if (amount) return `${formatAmount(displayCents(amount.cents), amount.currency)}${amount.reference ? '（参考）' : ''}`
  if (row.legacy_package) return row.status_display === '待核实' ? '待核实' : statusLabels[row.status]
  const referencePrice = selectionReferenceUnitPrice(row, line)
  return line.unit_price == null && referencePrice == null ? '待核价' : '待定结算数量'
}

function supplierTotals(amounts: (SelectionAmount | null)[]) {
  const totals = new Map<string, SelectionAmount>()
  let pending = 0
  for (const amount of amounts) {
    if (!amount) {
      pending += 1
      continue
    }
    const prior = totals.get(amount.currency)
    totals.set(amount.currency, { ...amount, cents: amount.cents + (prior?.cents ?? 0n),
      reference: amount.reference || !!prior?.reference })
  }
  return { totals: [...totals.values()], pending }
}

function listQuantityText(row: PayableTableRow, field: 'order_quantity' | 'received_quantity' | 'return_quantity' | 'accepted_quantity') {
  if (row.component) return quantityText(row.component[field], row.component.unit)
  const unit = receivingUnit(row)
  if (field === 'received_quantity') return quantityText(receivedQuantity(row), unit)
  if (field === 'return_quantity' || field === 'accepted_quantity') {
    if (row.quantity_review) return quantityText(row.quantity_review[field], unit)
    const weight = field === 'return_quantity' ? row.return_weight_kg : row.accepted_weight_kg
    return quantityText(unitText(unit) === 'KG' ? weight ?? row[field] : row[field], unit)
  }
  if (row.package_summary) return quantityText(row.package_summary.order_quantity, '套')
  return quantityText(row.quantity_review?.order_quantity, unit)
}

function packageBatchDates(component: PayableListPackageComponent) {
  return [...new Set(component.batches.map(batch => batch.inbound_date))].join(' / ') || '—'
}

function applyFilter(reset = false) {
  if (reset) {
    search.value = ''
    status.value = 'WAITING_PRICE'
    supplier.value = ''
    dates.value = null
    materialSection.value = undefined
  }
  applied.q = search.value.trim()
  applied.supplier_id = supplier.value || undefined
  applied.inbound_date_from = dates.value?.[0]
  applied.inbound_date_to = dates.value?.[1]
  page.value = 1
  void loadList()
}

function selectStatus(value: PurchasePayableStatus) {
  if (status.value === value) return
  status.value = value
  page.value = 1
  void loadList()
}

function selectMaterialSection(section?: PurchasePayableLineQuery['material_section']) {
  if (section === materialSection.value) return
  materialSection.value = section
  page.value = 1
  void loadList()
}

async function loadList() {
  if (!can('view')) return
  if (multiSelect.value) listTable.value?.clearSelection()
  loading.value = true
  listError.value = ''
  const query: PurchasePayableLineQuery = {
    ...applied,
    status: status.value,
    ...(materialSection.value ? { material_section: materialSection.value } : {}),
    page: page.value,
    page_size: 20,
  }
  try {
    const result = await fetchPurchasePayableLines(query)
    rows.value = result.data
    statusCounts.value = result.status_counts ?? {}
    total.value = result.meta.total
    page.value = result.meta.page
    loaded.value = true
  } catch (error) {
    listError.value = message(error)
    rows.value = []
    statusCounts.value = {}
    loaded.value = false
  } finally {
    loading.value = false
  }
}

async function loadOptions() {
  if (!can('view')) return
  optionsError.value = ''
  try {
    const options = await fetchPurchasePayableFilterOptions()
    suppliers.value = options.suppliers
    materialSections.value = options.material_sections
  } catch (error) {
    optionsError.value = message(error)
  }
}

function pricingLine(line: PurchasePayableLine): PricingFields {
  const review = line.quantity_review
  const basis = review?.settlement_basis
  return {
    line_id: line.line_id,
    unit_price: line.unit_price ?? '',
    price_unit_text: priceUnit(line) || '',
    price_source: line.price_source || '',
    price_remark: line.price_remark || line.price_confirmation_remark || '',
    ...(line.package?.can_close_short ? { short_delivery_reference: line.package.short_delivery_reference } : {}),
    ...(review?.selection_required && basis && basis !== 'MATCHED'
      ? { settlement_basis: basis, selection_quantity: review.selection_quantity }
      : {}),
  }
}

watch(() => [route.name, route.query.payable_id, warehouseMode.value && can('view')] as const, ([name, id, allowed]) => {
  if (name === 'finance-purchase-payables' && typeof id === 'string' && allowed) void openSelection([], id)
}, { immediate: true })
watch(selectionDialog, visible => {
  if (!visible) {
    selectionRequest?.abort()
    selectionRequest = undefined
    selectionLoading.value = false
    if (route.name === 'finance-purchase-payables' && route.query.payable_id) {
      void router.replace({ query: { ...route.query, payable_id: undefined } })
    }
  }
})
watch(() => warehouseMode.value && can('view'), enabled => {
  if (enabled) { void loadList(); void loadOptions() }
}, { immediate: true })
const reconciliationDocuments = computed(() => [...new Map(openedRows.value
  .filter(row => !row.legacy_package)
  .map(row => [row.payable_id, row.payable_number])).entries()])
</script>

<template>
  <section class="finance-purchase-payables erp-glass-list" @keydown.esc="cancelMultiSelect">
    <el-alert v-if="!can('view')" title="没有采购应付查看权限，请联系授权管理员。" type="warning" :closable="false" />
    <template v-else>
      <div class="erp-list-filter">
        <div class="erp-list-heading payable-page-heading">
          <div class="erp-list-title-row"><h1>采购应付</h1></div>
          <nav class="payable-underline-tabs" aria-label="采购应付来源">
            <button v-for="(label, key) in sources" :key="key" type="button" :class="{ active: source === key }"
              :aria-pressed="source === key" @click="source = key">{{ label }}</button>
          </nav>
          <div v-if="can('add')" class="payable-quick-actions">
            <el-button @click="adjustmentOpen = true">记调账/扣款</el-button>
            <el-button type="primary" @click="manualPanel?.begin()">财务手录</el-button>
          </div>
        </div>
        <div v-if="warehouseMode" class="erp-list-filters clean-filters">
          <el-input v-model="search" aria-label="搜索采购应付" placeholder="生产任务单号 / 物料 / 单号" clearable :disabled="loading"
            @keyup.enter="applyFilter()" @clear="applyFilter()" />
          <el-select v-model="supplier" aria-label="供应商" placeholder="全部供应商" clearable filterable
            :disabled="loading || !!optionsError" @change="applyFilter()">
            <el-option v-for="item in suppliers" :key="item.id" :value="item.id" :label="item.name || item.number" />
          </el-select>
          <el-select :model-value="materialSection ?? ''" aria-label="材料分区" placeholder="全部分区" clearable
            :disabled="loading" @update:model-value="(v: PurchasePayableLineQuery['material_section'] | '') => selectMaterialSection(v || undefined)">
            <el-option v-for="section in materialSections" :key="section.key" :value="section.key" :label="section.label" />
          </el-select>
          <el-date-picker v-model="dates" class="date-filter-picker" aria-label="入库日期范围" type="daterange" value-format="YYYY-MM-DD"
            start-placeholder="入库开始" end-placeholder="入库结束" range-separator="至" :disabled="loading" @change="applyFilter()" />
          <el-button v-if="filtered || search || supplier || dates" link type="info" :disabled="loading" @click="applyFilter(true)">重置</el-button>
        </div>
        <div v-else-if="source === 'manual'" class="erp-list-filters clean-filters">
          <el-input v-model="manualSearchDraft" aria-label="查询手录应付" placeholder="往来单位 / 原单号 / 生产任务单号" clearable
            @keyup.enter="manualSearchApplied = manualSearchDraft" @clear="manualSearchApplied = ''" />
          <el-button v-if="manualSearchDraft || manualSearchApplied" link type="info" @click="manualSearchDraft = ''; manualSearchApplied = ''">重置</el-button>
        </div>
        <div v-else-if="source === 'opening'" class="erp-list-filters clean-filters">
          <el-select v-model="openingSubTab" aria-label="期初或调账类型">
            <el-option value="opening" label="期初欠款 / 预付" />
            <el-option value="adjustment" label="月结调账 / 扣款" />
          </el-select>
          <el-input v-model="openingSearchDraft" aria-label="查询期初与调账" placeholder="往来单位 / 单号 / 原因" clearable
            @keyup.enter="openingSearchApplied = openingSearchDraft" @clear="openingSearchApplied = ''" />
          <el-button v-if="openingSearchDraft || openingSearchApplied" link type="info" @click="openingSearchDraft = ''; openingSearchApplied = ''">重置</el-button>
        </div>
        <form v-else-if="source === 'historical'" class="erp-list-filters clean-filters" role="search"
          @submit.prevent="historicalSearchApplied = historicalSearchDraft">
          <el-input v-model="historicalSearchDraft" aria-label="查询历史货款" placeholder="往来单位、生产任务单号或原单号" clearable
            @clear="historicalSearchApplied = ''" />
          <el-button v-if="historicalSearchDraft || historicalSearchApplied" link type="info" @click="historicalSearchDraft = ''; historicalSearchApplied = ''">重置</el-button>
        </form>
        <el-alert v-if="warehouseMode && optionsError" :title="`供应商选项加载失败：${optionsError}`" type="error" :closable="false"><el-button link @click="loadOptions">重试</el-button></el-alert>
      </div>
      <HistoricalPayablesPanel v-if="source === 'historical'" :external-query="historicalSearchApplied" hide-toolbar />
      <OpeningAndAdjustmentsPanel v-else-if="source === 'opening'" ref="openingPanel" party-type="SUPPLIER"
        :external-query="openingSearchApplied" :external-sub-tab="openingSubTab" />
      <ManualPayablesPanel ref="manualPanel" :show-list="source === 'manual'" default-party-type="suppliers"
        filter-party-type="SUPPLIER" :external-query="manualSearchApplied" hide-toolbar />
      <div v-if="warehouseMode" class="erp-list-data">
        <div class="erp-list-toolbar payable-status-toolbar">
          <nav class="erp-list-tabs status-tabs" aria-label="应付状态">
            <button v-for="tab in allStatusTabs" :key="tab" type="button" :class="{ active: status === tab }"
              :aria-pressed="status === tab" :disabled="loading" @click="selectStatus(tab)">
              <span>{{ statusLabels[tab] }}</span>
              <span v-if="(statusCounts[tab] ?? 0) > 0" class="tab-corner-badge">{{ statusCounts[tab] }}</span>
            </button>
          </nav>
          <div class="toolbar-right-actions">
            <el-button :type="multiSelect ? 'primary' : 'default'" :disabled="loading"
              :aria-disabled="multiSelect && !selectedRows.length" :class="{ 'is-disabled': multiSelect && !selectedRows.length }"
              @click="handleMultiSelect">{{ multiSelect ? '打开' : '多选' }}</el-button>
            <el-button :loading="loading" @click="loadList">刷新</el-button>
          </div>
        </div>
        <el-alert v-if="listError" type="error" :closable="false" :title="listError"><el-button link @click="loadList">重试</el-button></el-alert>
        <div v-loading="loading" class="erp-list-table-frame" :class="{ 'is-multi-select': multiSelect }" :aria-busy="loading">
          <el-table ref="listTable" :data="tableRows" row-key="listKey" height="100%"
            @row-click="togglePayableRowSelection" @selection-change="selectedRows = $event">
            <el-table-column type="selection" :width="multiSelect ? 44 : 1" align="center" class-name="payable-selection-column" />
            <el-table-column prop="production_task_number" label="生产任务单号" width="134" show-overflow-tooltip />
            <el-table-column label="入库日期" width="110" show-overflow-tooltip><template #default="{ row }">{{ row.component ? packageBatchDates(row.component) : row.inbound_date }}</template></el-table-column>
            <el-table-column prop="displayName" label="物料信息" width="184" show-overflow-tooltip />
            <el-table-column label="规格" width="220">
              <template #default="{ row }">
                <el-tooltip placement="top" :show-after="80" :disabled="!row.specificationAttributes.length">
                  <template #content>
                    <div v-for="field in row.specificationAttributes" :key="field.key">{{ field.label }}　{{ field.value }}</div>
                  </template>
                  <span class="purchase-specification" tabindex="0">{{ row.displaySpecification }}</span>
                </el-tooltip>
              </template>
            </el-table-column>
            <el-table-column prop="displayColor" label="颜色" width="100" show-overflow-tooltip />
            <el-table-column label="订单数量" width="116" align="right" show-overflow-tooltip><template #default="{ row }">{{ listQuantityText(row, 'order_quantity') }}</template></el-table-column>
            <el-table-column label="实收数量" width="116" align="right" show-overflow-tooltip><template #default="{ row }">{{ listQuantityText(row, 'received_quantity') }}</template></el-table-column>
            <el-table-column v-for="column in listQuantityColumns" :key="column.field" :label="column.label" width="102" align="right" show-overflow-tooltip>
              <template #default="{ row }">{{ listQuantityText(row, column.field) }}</template>
            </el-table-column>
            <el-table-column label="采购参考单价" :width="containsPackages ? 170 : 124" align="right" show-overflow-tooltip><template #default="{ row }">{{ listReferencePrice(row) }}</template></el-table-column>
            <el-table-column label="应付金额" width="114" align="right" show-overflow-tooltip><template #default="{ row }">{{ listPayableAmount(row) }}</template></el-table-column>
            <el-table-column v-if="status === 'WAITING_PAYMENT' || status === 'PARTIALLY_PAID' || status === 'PAID'" label="已付金额" width="102" align="right" show-overflow-tooltip><template #default="{ row }">{{ row.paid_amount ?? '0.00' }}</template></el-table-column>
            <el-table-column v-if="status === 'WAITING_PAYMENT' || status === 'PARTIALLY_PAID' || status === 'PAID'" label="剩余未付" width="102" align="right" show-overflow-tooltip><template #default="{ row }">{{ row.remaining_amount ?? '—' }}</template></el-table-column>
            <el-table-column label="应付状态" width="108"><template #default="{ row }"><el-tag :type="row.status === 'VOID' ? 'info' : (row.payment_status || row.status) === 'PAID' ? 'success' : (row.payment_status || row.status) === 'PARTIALLY_PAID' ? 'primary' : row.status === 'WAITING_PAYMENT' ? 'success' : 'warning'">{{ statusLabels[(row.payment_status || row.status) as PurchasePayableStatus] }}</el-tag></template></el-table-column>
            <el-table-column prop="supplier_name" label="供应商" width="150" show-overflow-tooltip />
            <el-table-column v-if="rows.some(row => row.package)" label="货款归属月份" width="124"><template #default="{ row }">{{ row.package?.settlement_month ?? '—' }}</template></el-table-column>
            <template #empty><span v-if="loading">正在加载采购应付…</span><span v-else-if="listError">采购应付尚未成功加载</span><div v-else-if="filtered">没有匹配的采购应付明细 <el-button link @click="applyFilter(true)">清除筛选</el-button></div><span v-else>暂无采购应付明细</span></template>
          </el-table>
        </div>
        <div class="erp-list-footer"><span v-if="loaded">共 {{ total }} 条计价明细</span><el-pagination v-if="loaded" v-model:current-page="page" :page-size="20" :total="total" :disabled="loading" layout="prev, pager, next" @current-change="loadList" /></div>
      </div>
    </template>
  </section>
  <AppWindowDialog v-model="selectionDialog" title="所选采购应付明细" fullscreen edge-to-edge :minimizable="false"
    :before-close="beforeCloseSelection">
    <div v-loading="selectionLoading" class="payable-detail">
      <el-alert v-if="selectionErrors.length" type="error" :closable="false" :title="selectionErrors.join('；')" />
      <div v-if="reconciliationDocuments.length" class="reconciliation-documents">
        <el-button v-for="[id, number] in reconciliationDocuments" :key="id" link type="primary"
          :disabled="selectionSaving" @click="reconciliationId = id">核对财务手录 · {{ number }}</el-button>
      </div>
      <section v-for="group in selectionSupplierGroups" :key="group.key" class="selection-supplier" :aria-label="group.name">
        <h3>{{ group.name }}</h3>
        <el-table :data="group.rows" row-key="listKey" :span-method="spanSelectionPricing" class="pricing-table selection-preview-table">
          <el-table-column prop="production_task_number" label="生产任务单号" width="120" show-overflow-tooltip />
          <el-table-column label="入库日期" width="102" show-overflow-tooltip><template #default="{ row }">{{ row.component ? packageBatchDates(row.component) : row.inbound_date }}</template></el-table-column>
          <el-table-column prop="displayName" label="物料信息" min-width="146" show-overflow-tooltip />
          <el-table-column prop="displaySpecification" label="规格" min-width="166" show-overflow-tooltip />
          <el-table-column prop="displayColor" label="颜色" width="80" show-overflow-tooltip />
          <el-table-column label="实收数量" width="98" align="right" show-overflow-tooltip><template #default="{ row }">{{ listQuantityText(row, 'received_quantity') }}</template></el-table-column>
          <el-table-column v-for="column in listQuantityColumns" :key="column.field" :label="column.label" width="90" align="right" show-overflow-tooltip>
            <template #default="{ row }">{{ listQuantityText(row, column.field) }}</template>
          </el-table-column>
          <el-table-column label="账期" width="86"><template #default="{ row }">{{ selectionRecords[row.payable_id]?.payment_term_months ? selectionRecords[row.payable_id].payment_term_months + " 个月" : "—" }}</template></el-table-column>
          <el-table-column label="到期月份" width="100"><template #default="{ row }">{{ selectionRecords[row.payable_id]?.due_month || "—" }}</template></el-table-column>
          <el-table-column label="应付状态" width="90" show-overflow-tooltip>
            <template #default="{ row }">
              <span :title="selectionRecords[row.payable_id]?.blocked_reason ?? undefined">
                {{ statusLabels[(selectionRecords[row.payable_id]?.status ?? row.status) as PurchasePayableStatus] }}
              </span>
            </template>
          </el-table-column>
          <el-table-column prop="settlement_basis" label="结算依据" width="168">
            <template #default="{ row }">
              <div v-if="row.draft && row.settlementOptions" class="selection-basis">
                <el-select v-model="row.draft.settlement_basis" :aria-label="`第${row.inputNumber}行结算依据`" placeholder="待选择"
                  size="small" :disabled="selectionSaving" @change="row.draft.selection_quantity = basisQuantity(row.settlementOptions, $event)">
                  <el-option v-if="row.settlementOptions.canChooseOrder" value="ORDER"
                    :label="`按订单 ${quantityText(row.settlementOptions.order_limit, row.settlementOptions.receipt_unit)}`" />
                  <el-option v-if="row.settlementOptions.canChooseAccepted" value="ACCEPTED"
                    :label="`按合格实收 ${quantityText(row.settlementOptions.accepted_option, row.settlementOptions.receipt_unit)}`" />
                  <el-option value="AGREED" label="按双方约定" />
                </el-select>
                <el-input v-if="row.draft.settlement_basis === 'AGREED'" v-model="row.draft.selection_quantity" size="small"
                  inputmode="decimal" :aria-label="`第${row.inputNumber}行本次结算数量`" placeholder="结算数量" :disabled="selectionSaving">
                  <template #suffix>{{ unitText(row.settlementOptions.receipt_unit) }}</template>
                </el-input>
                <el-input v-if="row.settlementOptions.needsReference && row.draft.settlement_basis === 'AGREED'"
                  v-model="row.draft.short_delivery_reference" size="small" maxlength="500" placeholder="供应商终交依据"
                  :aria-label="`第${row.inputNumber}行供应商终交依据`" :disabled="selectionSaving" />
              </div>
              <span v-else>{{ selectionBasisText(row, row.pricingLine) }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="reference_unit_price" label="采购参考单价" width="124" align="right" show-overflow-tooltip>
            <template #default="{ row }">{{ selectionReferencePrice(row, row.pricingLine ?? row) }}</template>
          </el-table-column>
          <el-table-column prop="amount" label="总价" width="132" align="right" show-overflow-tooltip>
            <template #default="{ row }">{{ selectionTotal(row, row.pricingLine ?? row, row.displayedAmount) }}</template>
          </el-table-column>
          <el-table-column prop="unit_price" label="核定单价" width="138" fixed="right">
            <template #default="{ row }">
              <el-input v-if="row.draft" v-model="row.draft.unit_price" size="small" inputmode="decimal"
                :aria-label="`第${row.inputNumber}行核定单价`" :disabled="selectionSaving"
                :placeholder="row.draft.defaultUnitPrice ? `默认 ${row.draft.defaultUnitPrice}` : '请输入单价'">
                <template #suffix>/{{ unitText(row.draft.price_unit_text) }}</template>
              </el-input>
              <span v-else>{{ row.legacy_package ? '—' : formatUnitPrice((row.pricingLine ?? row).unit_price, row.pricingLine ?? row) }}</span>
            </template>
          </el-table-column>
        </el-table>
        <div class="selection-supplier-total">
          <template v-if="group.totals.length">
            <span>{{ group.pending ? '已知金额合计' : '合计金额' }}</span>
            <strong v-for="amount in group.totals" :key="amount.currency">
              {{ formatAmount(displayCents(amount.cents), amount.currency) }}{{ amount.reference ? '（含参考）' : '' }}
            </strong>
            <span v-if="group.pending" class="selection-pending-amount">{{ group.pending }} 项金额待定</span>
          </template>
          <span v-else>合计金额待定</span>
        </div>
      </section>
      <el-empty v-if="!selectionLoading && !selectionSupplierGroups.length && !selectionErrors.length" description="暂无采购应付明细" />
    </div>
    <template #footer>
      <el-button v-if="selectionNeedsReview || selectionHasChanges" :type="selectionAwaitingConfirmation.length ? 'default' : 'primary'"
        :disabled="selectionLoading || selectionSaving || !selectionHasChanges" @click="saveSelection">
        {{ selectionNeedsReview ? '核对完成' : '保存修改' }}
      </el-button>
      <el-button v-if="selectionAwaitingConfirmation.length" type="primary"
        :disabled="selectionLoading || selectionSaving || !confirmableSelection.length" @click="confirmSelection">确认应付</el-button>
      <el-button v-if="!selectionNeedsReview && !selectionHasChanges && !selectionAwaitingConfirmation.length"
        :disabled="selectionSaving" @click="selectionDialog = false">关闭</el-button>
    </template>
  </AppWindowDialog>
  <AppWindowDialog :model-value="!!reconciliationId" title="核对财务手录" :width="980"
    @update:model-value="v => { if (!v) reconciliationId = '' }">
    <PayableReconciliation v-if="reconciliationId" :id="reconciliationId" source="warehouse" />
  </AppWindowDialog>
  <PayableAdjustmentDialog :visible="adjustmentOpen" default-party-type="SUPPLIER" @close="adjustmentOpen = false"
    @saved="openingPanel?.reload()" />
</template>

<style scoped lang="scss">
:global(.purchase-payable-confirm-suppliers) {
  margin: 0;
  padding: 0;
  list-style: none;
  max-height: 45vh;
  overflow: auto;
  overflow-wrap: anywhere;
}
:global(.purchase-payable-confirm-suppliers li + li) { margin-top: 6px; }
.finance-purchase-payables { --erp-list-row-height: 34px; }
.finance-purchase-payables .payable-page-heading { display: flex; align-items: center; flex-wrap: wrap; height: auto; gap: 8px 24px; }
.finance-purchase-payables .payable-page-heading:only-child { margin-bottom: 0; }
.payable-underline-tabs { display: flex; align-items: center; gap: 20px; }
.payable-underline-tabs button {
  position: relative; padding: 6px 2px; border: 0; background: transparent; cursor: pointer;
  font-size: 14px; font-weight: 500; color: var(--erp-color-text-secondary, #5c6670); transition: color .15s;
}
.payable-underline-tabs button:hover { color: var(--erp-color-text-primary, #1f2937); }
.payable-underline-tabs button.active { color: var(--erp-color-brand, #2563eb); font-weight: 600; }
.payable-underline-tabs button.active::after {
  content: ''; position: absolute; left: 0; right: 0; bottom: -2px; height: 2px;
  border-radius: 2px; background: var(--erp-color-brand, #2563eb);
}
.payable-quick-actions { margin-left: auto; display: flex; align-items: center; gap: 8px; }
.clean-filters { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.clean-filters > .el-input { flex: 0 0 230px; width: 230px; }
.clean-filters > .el-select { flex: 0 0 150px; width: 150px; }
.clean-filters :deep(.date-filter-picker),
.clean-filters :deep(.el-date-editor.el-input__wrapper) { flex: 0 0 240px !important; width: 240px !important; max-width: 240px !important; }
.finance-purchase-payables .payable-status-toolbar { justify-content: space-between; align-items: center; overflow: visible !important; padding-top: 8px; }
.toolbar-right-actions { display: flex; align-items: center; gap: 8px; }
.status-tabs { overflow: visible !important; padding: 4px 4px 0 0; }
.status-tabs button { position: relative; overflow: visible !important; }
.tab-corner-badge {
  position: absolute; top: -7px; right: -7px; z-index: 2; min-width: 18px; height: 18px; padding: 0 5px;
  border-radius: 999px; background: var(--erp-color-danger, #e5484d); color: #fff;
  font-size: 11px; line-height: 18px; text-align: center; font-weight: 600; pointer-events: none;
}
.finance-purchase-payables .erp-list-heading h1 { font: 700 34px/44px 'Noto Serif SC Variable', 'Noto Serif SC', serif !important; }
.finance-purchase-payables .erp-list-table-frame :deep(th.el-table__cell) { height: 44px !important; }
.finance-purchase-payables .erp-list-table-frame :deep(th.el-table__cell),
.finance-purchase-payables .erp-list-table-frame :deep(td.el-table__cell) { border-right: 0; }
.finance-purchase-payables .erp-list-table-frame :deep(.cell) { white-space: nowrap; }
.erp-list-table-frame:not(.is-multi-select) :deep(.payable-selection-column) { visibility: hidden; }
.erp-list-table-frame:not(.is-multi-select) :deep(.payable-selection-column .cell) { display: none; }
.erp-list-table-frame.is-multi-select :deep(.el-table__row) { cursor: pointer; }
.purchase-specification { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.finance-purchase-payables .erp-list-filters { flex-wrap: nowrap; white-space: nowrap; overflow-x: auto; }
.finance-purchase-payables .erp-list-filters > .el-input { width: 250px; min-width: 170px; }
.finance-purchase-payables .erp-list-filters > label { flex: none; }
.finance-purchase-payables .erp-list-filters .el-select { width: 160px; }
.finance-purchase-payables .date-filter :deep(.el-date-editor) { width: 260px; flex: none; }
.payable-status-filter { display: flex; flex: none; gap: 6px; }
.payable-status-filter .el-button + .el-button { margin-left: 0; }
.payable-status-count { margin-left: 5px; padding: 1px 5px; border-radius: 8px; background: color-mix(in srgb, currentColor 13%, transparent); }
.finance-purchase-payables .erp-list-toolbar { justify-content: space-between; flex-wrap: nowrap; }
.finance-purchase-payables .erp-list-tabs { flex: 1; min-width: 0; flex-wrap: nowrap; overflow-x: auto; }
.finance-purchase-payables .erp-list-tabs > button { flex: none; white-space: nowrap; }
.payable-detail { display: grid; gap: 16px; min-width: 0; color: var(--erp-color-text-primary); }
.selection-supplier { display: grid; gap: 6px; min-width: 0; }
.selection-supplier h3 { margin: 0; font-size: 15px; font-weight: 600; }
.selection-supplier-total {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  align-items: baseline;
  gap: 6px 12px;
  padding: 6px 10px;
  border-bottom: 1px solid var(--erp-table-border);
  font-size: 13px;
}
.selection-pending-amount { color: var(--erp-color-text-secondary); }
.pricing-table {
  min-width: 0;
  width: 100%;
  container-type: inline-size;
  --el-table-border-color: var(--erp-table-border);
  --el-table-header-bg-color: var(--erp-table-header-background);
  --el-table-tr-bg-color: var(--erp-table-background);
  --el-table-text-color: var(--erp-table-text);
  --el-table-header-text-color: var(--erp-table-header-text);
}
.pricing-table :deep(th.el-table__cell) { height: 44px; padding-block: 0; }
.pricing-table :deep(td.el-table__cell) { height: 34px; padding-block: 0; }
.pricing-table :deep(.cell) { padding-inline: 16px; font-size: 12px; line-height: 18px; white-space: nowrap; }
.selection-preview-table :deep(.cell) { padding-inline: 10px; }
.selection-basis { display: grid; gap: 4px; padding-block: 4px; }
@media (max-width: 760px) {
  .finance-purchase-payables .erp-list-filters > label { max-width: 100%; }
}
</style>
