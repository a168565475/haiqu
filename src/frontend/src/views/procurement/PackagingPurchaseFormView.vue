<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ArrowDown } from '@element-plus/icons-vue'
import { ElMessage } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import backIcon from '@/assets/procurement/create-back.svg'
import refreshIcon from '@/assets/procurement/create-refresh.svg'
import rightIcon from '@/assets/procurement/create-right.svg'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import {
  fetchPackagingPurchaseOptions, fetchPackagingPurchasePage, fetchPackagingPurchaseSourcePage,
  preparePackagingPurchasePage, writePackagingPurchasePage,
} from '@/api/purchaseGroups'
import { useAuthStore } from '@/stores/auth'
import type { PackagingPurchaseOptions, PackagingPurchaseSource, PackagingPurchaseSourcesPage, PackagingRequirementInput, PurchaseBatchInput, PurchaseGroup, PurchaseGroupProgressLine } from '@/types/purchaseGroup'
import type { PurchaseBatchType } from '@/types/purchaseOrder'
import { compactDecimal } from '@/utils/compactDecimal'
import { createClientUuid } from '@/utils/clientUuid'
import { materialAttributeTable, materialAttributeText } from '@/utils/materialAttributes'
import { purchaseMaterialName, purchaseMaterialSpecification, purchaseMaterialColor } from './purchaseMaterialDisplay'
import { canFillFirstPurchaseBatch } from './purchaseGroupDisplay'
import PurchaseQuantitySources from './PurchaseQuantitySources.vue'
import PackagingPrintFiles from './PackagingPrintFiles.vue'
import PackagingRequirementDialog from './PackagingRequirementDialog.vue'
import { decimalParts, formatScaled, scaledProduct } from './purchaseAmounts'

import { allocateTaskQuantity, combinedSource, groupPackagingRows, sumQuantities, type PackagingLine } from './packagingPurchaseRows'

interface PurchaseReview {
  action: 'save' | 'confirm'
  rows: PackagingLine[]
  batch?: PurchaseBatchInput
  etag: string
  error: string
  uncertain: boolean
  publishSheets: boolean
}

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const canPurchase = computed(() => auth.user?.is_superuser || auth.hasPermission('procurement.manage_packagingpurchase'))
const groups = ref<PurchaseGroup[]>([])
const sources = ref<PackagingPurchaseSource[]>([])
const unavailableProducts = ref<PackagingPurchaseSourcesPage['unavailable_products']>([])
const options = ref<PackagingPurchaseOptions | null>(null)
const printFiles = reactive(new Map<string, File[]>())
function selectedPrintFiles(members: PackagingLine[]) {
  return [...new Set(members.flatMap(member => printFiles.get(member.purchase_group_line_id) ?? []))]
}
function changePrintFiles(members: PackagingLine[], files: File[]) {
  const previous = new Set(selectedPrintFiles(members))
  const added = files.filter(file => !previous.has(file))
  for (const member of members) {
    const kept = (printFiles.get(member.purchase_group_line_id) ?? []).filter(file => files.includes(file))
    printFiles.set(member.purchase_group_line_id, [...kept, ...added])
  }
}
const inputs = reactive(new Map<string, PackagingLine>())
const sessionId = ref('')
const etag = ref('')
const batchType = ref<PurchaseBatchType>('NORMAL')
const busy = ref(false)
const pendingTaskIds = ref<string[] | null>(null)
const error = ref('')
const review = ref<PurchaseReview | null>(null)
const requirement = ref<{ operation: Exclude<PackagingRequirementInput['operation'], 'separate'>; group?: PurchaseGroup; line?: PurchaseGroupProgressLine; lines?: PurchaseGroupProgressLine[] } | null>(null)
let requestVersion = 0

const sourcesByTask = computed(() => {
  const tasks = new Map<string, PackagingPurchaseSource[]>()
  for (const source of sources.value) {
    if (source.existing_purchase_group_id) continue
    const list = tasks.get(source.production_task_id)
    if (list) list.push(source)
    else tasks.set(source.production_task_id, [source])
  }
  return tasks
})
const openGroups = computed(() => [
  ...(options.value?.unstarted_purchase_groups ?? []), ...(options.value?.partially_filled_purchase_groups ?? []),
])
const taskOptions = computed(() => {
  const tasks = new Map([...sourcesByTask.value].map(([id, list]) => [id, list[0]!.task_number]))
  for (const group of openGroups.value) tasks.set(group.production_task_id, group.task_number)
  for (const group of groups.value) tasks.set(group.production_task_id, group.production_task_number_snapshot)
  return [...tasks].map(([id, number]) => ({ id, number }))
})
const selectedTasks = computed(() => [...new Set(groups.value.map(group => group.production_task_id))])
const groupIds = computed(() => groups.value.map(group => group.id))
const supplierChoices = computed(() => options.value?.suppliers ?? [])
const currencyId = computed(() => options.value?.currencies.find(currency => currency.code === 'CNY')?.id)
const supplierNames = computed(() => new Map(supplierChoices.value.map(supplier => [supplier.id, supplier.supplier_name])))
const savedDrafts = computed(() => groups.value.flatMap(group => (group.batch_page?.draft_orders ?? [])
  .map(order => ({ ...order, taskNumber: group.production_task_number_snapshot }))))
const confirmed = computed(() => groups.value.some(group => group.batches.some(batch =>
  batch.batch_session_id === sessionId.value && batch.status !== 'DRAFT')))

function availableLines(group: PurchaseGroup) {
  const external = new Set(group.progress.external_supply_line_ids ?? [])
  const lines = group.progress.lines
  const lineIds = new Set(lines.map(line => line.id))
  const replacements = new Map<string, PurchaseGroupProgressLine[]>()
  const originalLines: PurchaseGroupProgressLine[] = []
  for (const line of lines) {
    const parent = line.source_snapshot.packaging_replaces_line_id
    if (parent && lineIds.has(parent)) {
      const siblings = replacements.get(parent) ?? []
      siblings.push(line)
      replacements.set(parent, siblings)
    } else {
      originalLines.push(line)
    }
  }
  const visible: PurchaseGroupProgressLine[] = []
  function appendLine(line: PurchaseGroupProgressLine) {
    if (!external.has(line.id) && compactDecimal(line.remaining_purchase_quantity, '') !== '0') visible.push(line)
    // 原规格余量为零时仍从原位置展开，后续再次换规格也沿用这个位置。
    replacements.get(line.id)?.forEach(appendLine)
  }
  originalLines.forEach(appendLine)
  return visible
}

const sourceRows = computed(() => groups.value.flatMap(group => availableLines(group).map(line => inputs.get(line.id)!)))
const blockedGroups = computed(() => groups.value.filter(group =>
  group.combined_into_group_id || group.manual_completed_at || group.progress.status === 'UNKNOWN'))
const blockedGroupIds = computed(() => new Set(blockedGroups.value.map(group => group.id)))
const requirementGroups = computed(() => groups.value.filter(group => !blockedGroupIds.value.has(group.id)))
const tableRows = computed(() => groupPackagingRows(sourceRows.value, blockedGroupIds.value))
const editableRows = computed(() => sourceRows.value.filter(row => !blockedGroupIds.value.has(row.group_id)))
const tableAttributes = computed(() => attributesFor(tableRows.value))
const reviewAttributes = computed(() => attributesFor(review.value?.rows ?? []))
const commonSupplier = computed(() => {
  const supplier = editableRows.value[0]?.supplier_id
  return supplier && editableRows.value.every(row => row.supplier_id === supplier) ? supplier : null
})
const commonDelivery = computed(() => {
  const date = editableRows.value[0]?.delivery_date
  return date && editableRows.value.every(row => row.delivery_date === date) ? date : ''
})
const canEdit = computed(() => !!etag.value && !busy.value && !confirmed.value)
const lockedTasks = computed(() => new Set(groups.value.filter(group => group.batch_page?.draft_orders?.length)
  .map(group => group.production_task_id)))
const emptyTableText = computed(() => {
  if (groups.value.length) return '暂无待采购包材'
  if (busy.value) return '正在读取包材采购资料…'
  return taskOptions.value.length ? '选择生产任务单后即可填写包材' : '暂无可采购包材的生产任务单'
})

function canEditRow(row: PackagingLine) {
  return canEdit.value && !blockedGroupIds.value.has(row.group_id)
}

function openRequirement(operation: 'add' | 'adjust' | 'skip', members?: PackagingLine[]) {
  requirement.value = { operation, ...(members && {
    group: groups.value.find(group => group.id === members[0]!.group_id),
    line: combinedSource(members), lines: members.map(row => row.source),
  }) }
}

function applyRequirement(page: { groups: PurchaseGroup[]; etag: string }) {
  mergePage(page)
  ElMessage.success('包材需求已更新。')
}

type CommercialField = 'unit_price' | 'delivery_date' | 'supplier_id'
function commonValue(members: PackagingLine[], field: CommercialField) {
  const first = members[0]![field]
  return members.every(row => row[field] === first) ? first : undefined
}

function updateTerms(members: PackagingLine[], field: CommercialField, value: string | null) {
  for (const row of members) {
    if (field === 'supplier_id') row.supplier_id = value
    else row[field] = value ?? ''
  }
}

const quantityDrafts = reactive(new Map<string, { value: string; error: string }>())
const quantityKey = (rows: PackagingLine[]) => rows.map(row => row.purchase_group_line_id).join(',')
function taskQuantity(rows: PackagingLine[]) {
  if (rows.length === 1) return rows[0]!.actual_purchase_quantity
  return quantityDrafts.get(quantityKey(rows))?.value ?? sumQuantities(rows.map(row => row.actual_purchase_quantity || '0')) ?? ''
}
function setTaskQuantity(rows: PackagingLine[], value: string) {
  const issue = allocateTaskQuantity(rows, value)
  if (rows.length > 1) quantityDrafts.set(quantityKey(rows), { value, error: issue })
}
const quantityError = computed(() => tableRows.value.flatMap(row => row.tasks.map(task =>
  quantityDrafts.get(quantityKey(task.members))?.error)).find(Boolean))

function attributesFor(rows: PackagingLine[]) {
  const table = materialAttributeTable(rows.map(row => row.source.source_snapshot))
  const combinedLabels = ['材质', '纸质/材质', '规格', '尺寸', '长宽尺寸', '长宽高尺寸', '颜色', '色号', '色卡']
  return { columns: table.columns.filter(label => !combinedLabels.includes(label)), cells: table.cells }
}

function positive(value: string) {
  return (decimalParts(value)?.digits ?? 0n) > 0n
}

const readyRows = computed(() => editableRows.value.filter(row =>
  positive(row.actual_purchase_quantity) && positive(row.unit_price)))
const pricedMaterials = computed(() => {
  const ready = new Set(readyRows.value)
  return tableRows.value.filter(row => row.members.some(member => ready.has(member)))
})
const completeLineCount = computed(() => pricedMaterials.value.filter(row =>
  row.members.every(member => !positive(member.actual_purchase_quantity) ||
    (member.supplier_id && member.delivery_date && positive(member.unit_price)))).length)
const supplierCount = computed(() => new Set(readyRows.value.flatMap(row => row.supplier_id ? [row.supplier_id] : [])).size)
const totalAmount = computed(() => {
  const amounts = [
    ...readyRows.value.map(row => scaledProduct(row.actual_purchase_quantity, row.unit_price)),
    ...savedDrafts.value.map(order => scaledProduct('1', order.total_amount ?? '')),
  ]
  if (!amounts.length || amounts.includes(null)) return '待计算'
  return '¥ ' + formatScaled(amounts.reduce<bigint>((total, amount) => total + (amount ?? 0n), 0n))
})
const draftSuppliers = computed(() => {
  const ids = new Set(readyRows.value.map(row => row.supplier_id))
  return supplierChoices.value.filter(supplier => ids.has(supplier.id))
})
function queryIds() {
  return [...new Set([route.query.group_ids].flat().filter((value): value is string => typeof value === 'string'))]
}

function errorMessage(cause: unknown, fallback: string) {
  const result = (cause as { response?: { data?: { error?: { message?: string }; detail?: string } } })?.response?.data
  return result?.error?.message || result?.detail || fallback
}

function mergePage(page: { groups: PurchaseGroup[]; etag: string }, submitted: string[] = []) {
  const unstarted = new Map(options.value?.unstarted_purchase_groups?.map(group => [group.id, group]))
  const partial = new Map(options.value?.partially_filled_purchase_groups?.map(group => [group.id, group]))
  for (const group of page.groups) {
    const option = { id: group.id, production_task_id: group.production_task_id, task_number: group.production_task_number_snapshot }
    unstarted.delete(group.id)
    partial.delete(group.id)
    if (canFillFirstPurchaseBatch(group, true)) unstarted.set(group.id, option)
    else if (group.batches.length && !group.manual_completed_at && !group.combined_into_group_id
      && group.progress.status !== 'UNKNOWN' && availableLines(group).some(line => positive(line.remaining_purchase_quantity ?? ''))) {
      partial.set(group.id, option)
    }
    for (const source of availableLines(group)) {
      const previous = inputs.get(source.id)
      if (previous && !submitted.includes(source.id)) {
        const oldRemaining = compactDecimal(previous.source.remaining_purchase_quantity, '')
        const remaining = compactDecimal(source.remaining_purchase_quantity, '')
        const entered = scaledProduct(previous.actual_purchase_quantity, '1')
        const limit = scaledProduct(remaining, '1')
        if (remaining !== oldRemaining && (previous.actual_purchase_quantity === oldRemaining ||
          (entered !== null && limit !== null && entered > limit))) {
          previous.actual_purchase_quantity = remaining
        }
        previous.source = source
      } else {
        const snapshot = source.source_snapshot
        inputs.set(source.id, {
          purchase_group_line_id: source.id, group_id: group.id, task_id: group.production_task_id, task_number: group.production_task_number_snapshot,
          source, material_name: snapshot.part_name_snapshot || snapshot.material_snapshot || snapshot.raw_material_snapshot,
          supplier_id: previous?.supplier_id ?? null, delivery_date: previous?.delivery_date ?? '',
          actual_purchase_quantity: compactDecimal(source.remaining_purchase_quantity, ''), unit_price: '',
        })
      }
    }
  }
  if (options.value) {
    options.value.unstarted_purchase_groups = [...unstarted.values()]
    options.value.partially_filled_purchase_groups = [...partial.values()]
  }
  quantityDrafts.clear()
  groups.value = page.groups
  etag.value = page.etag
}

async function loadPage(preserveInputs = false) {
  if (!canPurchase.value) return
  const version = ++requestVersion
  pendingTaskIds.value = null
  const requestedGroups = queryIds()
  const existingSession = typeof route.query.batch_session_id === 'string' ? route.query.batch_session_id : ''
  const fromNotice = typeof route.query.production_task_id === 'string' ? route.query.production_task_id : ''
  sessionId.value = existingSession || createClientUuid()
  if (!preserveInputs) {
    groups.value = []
    inputs.clear()
    printFiles.clear()
    etag.value = ''
    batchType.value = 'NORMAL'
    review.value = null
    requirement.value = null
  }
  error.value = ''
  busy.value = true
  try {
    const [sourcePage, nextOptions, page] = await Promise.all([
      fetchPackagingPurchaseSourcePage(),
      fetchPackagingPurchaseOptions(),
      requestedGroups.length || (route.name === 'packaging-purchase-batch' && existingSession)
        ? fetchPackagingPurchasePage(requestedGroups, sessionId.value) : null,
    ])
    if (version !== requestVersion) return
    sources.value = sourcePage.data
    unavailableProducts.value = sourcePage.unavailable_products
    options.value = nextOptions
    if (page) {
      mergePage(page)
      if (!preserveInputs) {
        const draft = page.groups.flatMap(group => group.batches).find(batch =>
          batch.batch_session_id === sessionId.value && batch.status === 'DRAFT')
        if (draft) batchType.value = draft.batch_type
      }
    }
    if (fromNotice && !page) {
      const existingGroupIds = [...new Set(sourcePage.data.flatMap(source =>
        source.production_task_id === fromNotice && source.existing_purchase_group_id ? [source.existing_purchase_group_id] : []))]
      if (existingGroupIds.length || sourcesByTask.value.has(fromNotice)) {
        busy.value = false
        await changeTasks([fromNotice], existingGroupIds)
      }
    }
  } catch (cause) {
    if (version === requestVersion) error.value = errorMessage(cause, '包材采购明细读取失败。')
  } finally {
    if (version === requestVersion) busy.value = false
  }
}

async function changeTasks(next: string[], noticeGroupIds: string[] = []) {
  if (busy.value || confirmed.value) return
  if ([...lockedTasks.value].some(id => !next.includes(id))) {
    ElMessage.warning('已保存供应商草稿的任务需保留在本批。')
    return
  }
  const addedTasks = new Set(next.filter(id => !selectedTasks.value.includes(id)))
  const existingTaskGroups = sources.value.flatMap(source =>
    addedTasks.has(source.production_task_id) && source.existing_purchase_group_id ? [source.existing_purchase_group_id] : [])
  const keptGroupIds = [...new Set([
    ...noticeGroupIds, ...existingTaskGroups,
    ...groups.value.filter(group => next.includes(group.production_task_id)).map(group => group.id),
    ...openGroups.value.filter(group => addedTasks.has(group.production_task_id)).map(group => group.id),
  ])]
  const sourcesToPrepare = [...addedTasks].flatMap(id => sourcesByTask.value.get(id) ?? [])
  const version = ++requestVersion
  error.value = ''
  busy.value = true
  pendingTaskIds.value = next
  try {
    let page = { groups: [] as PurchaseGroup[], etag: '' }
    if (sourcesToPrepare.length) {
      page = await preparePackagingPurchasePage(sourcesToPrepare, keptGroupIds, sessionId.value)
    } else if (keptGroupIds.length) {
      page = await fetchPackagingPurchasePage(keptGroupIds, sessionId.value)
    }
    if (version !== requestVersion) return
    if (sourcesToPrepare.length) {
      const preparedBoms = new Set(sourcesToPrepare.map(source => source.bom_id))
      sources.value = sources.value.filter(source => !preparedBoms.has(source.bom_id))
    }
    mergePage(page)
    await router.replace({
      name: page.groups.length ? 'packaging-purchase-batch' : 'packaging-purchase-create',
      query: page.groups.length ? { group_ids: groupIds.value, batch_session_id: sessionId.value } : {},
    })
    if (sourcesToPrepare.length) ElMessage.success('包材采购需求已就绪。')
  } catch (cause) {
    if (version === requestVersion) error.value = errorMessage(cause, '加载所选任务的包材明细失败。')
  } finally {
    if (version === requestVersion) {
      pendingTaskIds.value = null
      busy.value = false
    }
  }
}

watch(() => route.fullPath, () => {
  if (route.name !== 'packaging-purchase-create' && route.name !== 'packaging-purchase-batch') return
  const alreadyDisplayed = !!sessionId.value && route.query.batch_session_id === sessionId.value
    && queryIds().join(',') === groupIds.value.join(',')
  if (!alreadyDisplayed) void loadPage()
}, { immediate: true })

function bulkSupplier(supplierId: string | null) {
  for (const row of editableRows.value) row.supplier_id = supplierId
}

function bulkDelivery(deliveryDate: string | null) {
  for (const row of editableRows.value) row.delivery_date = deliveryDate ?? ''
}

function amountText(row: { members: PackagingLine[] }) {
  const amounts = row.members.map(member => scaledProduct(member.actual_purchase_quantity, member.unit_price))
  return amounts.every(value => value === null) ? '—' : formatScaled(amounts.reduce<bigint>((sum, value) => sum + (value ?? 0n), 0n))
}

function openReview(action: 'save' | 'confirm', supplierId?: string) {
  if (!canEdit.value || quantityError.value) return
  const rows = supplierId ? readyRows.value.filter(row => row.supplier_id === supplierId) : readyRows.value
  const incomplete = rows.find(row => !row.supplier_id || !row.delivery_date)
  if (incomplete) {
    error.value = '任务 ' + incomplete.task_number
      + ' 第 ' + incomplete.source.line_number + ' 行需要填写供应商和采购交期。'
    return
  }
  if (rows.length && !currencyId.value) {
    error.value = '系统未找到人民币（CNY）采购币种。'
    return
  }
  error.value = ''
  review.value = {
    action, rows, etag: etag.value, error: '', uncertain: false, publishSheets: action === 'confirm',
    ...(rows.length ? { batch: {
      request_id: createClientUuid(), currency_id: currencyId.value!, batch_type: batchType.value,
      lines: rows.map(row => ({
        purchase_group_line_id: row.purchase_group_line_id,
        supplier_id: row.supplier_id,
        delivery_date: row.delivery_date,
        actual_purchase_quantity: row.actual_purchase_quantity.trim(),
        unit_price: row.unit_price.trim(),
      })),
    } } : {}),
  }
}

function showSupplierSheets() {
  void router.push({ name: 'supplier-purchase-sheets', query: { purchase_scope: 'PACKAGING', batch_session_id: sessionId.value } })
}

async function submitReview() {
  const submission = review.value
  if (!submission || busy.value) return
  const version = requestVersion
  busy.value = true
  submission.error = ''
  try {
    const page = await writePackagingPurchasePage(submission.action, groupIds.value, sessionId.value, submission.etag,
      submission.batch, printFiles, submission.publishSheets)
    if (review.value !== submission) return
    for (const row of submission.rows) printFiles.delete(row.purchase_group_line_id)
    mergePage(page, submission.rows.map(row => row.purchase_group_line_id))
    review.value = null
    if (submission.action === 'confirm') {
      const needsPublication = page.groups.some(group => group.batches.some(batch =>
        batch.batch_session_id === sessionId.value && batch.status === 'SUBMITTED'))
      if (needsPublication || !submission.publishSheets) {
        ElMessage.success('本批包材采购已确认。')
        showSupplierSheets()
      } else {
        ElMessage.success('本批供应商采购表已发布。')
      }
    } else {
      ElMessage.success('供应商草稿已保存。')
    }
  } catch (cause) {
    if (review.value !== submission) return
    const status = (cause as { response?: { status?: number } })?.response?.status
    submission.uncertain = !status || status >= 500
    submission.error = submission.uncertain
      ? '提交结果尚未确认。请重试本次提交。'
      : errorMessage(cause, '包材采购提交失败。')
    if (status === 412) error.value = '采购需求已变化。请关闭核对窗口后刷新。'
  } finally {
    if (version === requestVersion) busy.value = false
  }
}
</script>

<template>
  <section v-if="canPurchase" class="purchase-form-page erp-glass-form" data-testid="packaging-purchase-form">
    <header class="page-heading">
      <div><h1>填写包材采购</h1></div>
      <div class="page-actions">
        <ElButton :disabled="busy" @click="router.push({ name: 'packaging-purchases' })">
          <img class="purchase-icon" :src="backIcon" alt="" />返回列表
        </ElButton>
        <ElButton :disabled="busy" @click="loadPage(true)"><img class="purchase-icon" :src="refreshIcon" alt="" />刷新</ElButton>
      </div>
    </header>

    <ElAlert v-if="error" type="error" :title="error" :closable="false" show-icon />
    <ElAlert v-for="item in unavailableProducts.filter(product => selectedTasks.includes(product.production_task_id))"
      :key="item.production_task_id + ':' + item.product_line_number" type="warning" :closable="false" show-icon
      :title="(taskOptions.find(task => task.id === item.production_task_id)?.number || '') + ' 第 ' + item.product_line_number +
        ' 款 ' + item.product_name + ' 未带入本次 BOM。' + item.reason" />
    <ElAlert v-for="group in blockedGroups" :key="group.id" type="warning" :closable="false" show-icon
      :title="group.production_task_number_snapshot + ' · ' + (group.combined_into_group_id
        ? '采购需求已合并' : group.manual_completed_at ? '包材采购已完成' : '包材采购来源待核对')">
      <RouterLink v-if="group.combined_into_group_id"
        :to="{ name: 'packaging-purchase-detail', params: { id: group.combined_into_group_id } }">查看合并后的需求</RouterLink>
    </ElAlert>

    <section class="detail-card">
      <header>
        <div class="detail-title-context"><h2>采购明细</h2><span>{{ tableRows.length }} 项</span>
          <ElButton type="primary" plain :disabled="!canEdit || !requirementGroups.length" @click="openRequirement('add')">新增包材</ElButton>
        </div>
        <div class="detail-header-actions">
          <label class="bulk-field bulk-field--task">
            <span>生产任务单</span>
            <ElSelect :model-value="pendingTaskIds ?? selectedTasks" multiple filterable collapse-tags :max-collapse-tags="2" collapse-tags-tooltip
              placeholder="选择生产任务单" aria-label="生产任务单" data-testid="packaging-task-select" :loading="busy"
              :disabled="busy || confirmed" @change="changeTasks">
              <ElOption v-for="task in taskOptions" :key="task.id" :label="task.number" :value="task.id"
                :disabled="lockedTasks.has(task.id)" />
            </ElSelect>
          </label>
          <label class="bulk-field bulk-field--batch-type">
            <span>批次类型</span>
            <ElSelect v-model="batchType" aria-label="采购批次类型" :disabled="!canEdit">
              <ElOption value="NORMAL" label="正常采购" />
              <ElOption value="SUPPLEMENT" label="补料" />
            </ElSelect>
          </label>
          <label class="bulk-field bulk-field--supplier">
            <span>统一供应商</span>
            <ElSelect :model-value="commonSupplier" filterable clearable :value-on-clear="null" placeholder="选择包材供应商"
              aria-label="统一供应商" :disabled="!canEdit || !editableRows.length" @change="bulkSupplier">
              <ElOption v-for="supplier in supplierChoices" :key="supplier.id" :label="supplier.supplier_name" :value="supplier.id" />
            </ElSelect>
          </label>
          <label class="bulk-field bulk-field--date">
            <span>统一交期</span>
            <ElDatePicker :model-value="commonDelivery" type="date" value-format="YYYY-MM-DD" aria-label="统一交期"
              placeholder="选择后同步全部" :disabled="!canEdit || !editableRows.length" @update:model-value="bulkDelivery" />
          </label>
        </div>
      </header>
      <!-- 包材类型改变附加列时重建表格，避免数量与单价输入框被复用到同一列。 -->
      <template v-for="group in groups" :key="group.id">
        <div v-for="batch in group.batches.filter(item => item.batch_session_id === sessionId && item.print_files?.length)" :key="batch.id">
          <template v-for="line in group.progress.lines" :key="line.id">
            <div v-if="batch.print_files?.some(file => file.purchase_group_line_id === line.id)">
              {{ group.production_task_number_snapshot }} · {{ batch.order_number }} · 第 {{ line.line_number }} 项
              {{ purchaseMaterialName(line.source_snapshot, line.source_snapshot.part_name_snapshot) }}
              <PackagingPrintFiles :files="batch.print_files.filter(file => file.purchase_group_line_id === line.id)" />
            </div>
          </template>
        </div>
      </template>
      <ElTable :key="JSON.stringify(tableAttributes.columns)" :data="tableRows" row-key="purchase_group_line_id" height="100%" class="erp-table-editor purchase-lines"
        data-testid="packaging-material-table">
        <ElTableColumn label="生产任务单号" width="124" fixed="left" show-overflow-tooltip>
          <template #default="{ row }"><strong class="primary-cell">{{ row.task_number }}</strong></template>
        </ElTableColumn>
        <ElTableColumn prop="source.source_snapshot.product_name_snapshot" label="产品" width="128" show-overflow-tooltip />
        <ElTableColumn label="物料信息" width="208">
          <template #default="{ row }"><strong class="primary-cell" :title="materialAttributeText(row.source.source_snapshot)">{{ purchaseMaterialName(row.source.source_snapshot, row.material_name) }}</strong></template>
        </ElTableColumn>
        <ElTableColumn label="规格" width="168" show-overflow-tooltip>
          <template #default="{ row }">{{ purchaseMaterialSpecification(row.source.source_snapshot) }}</template>
        </ElTableColumn>
        <ElTableColumn label="颜色" width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ purchaseMaterialColor(row.source.source_snapshot) }}</template>
        </ElTableColumn>
        <ElTableColumn v-for="column in tableAttributes.columns" :key="column" :label="column"
          :width="Math.max(106, column.length * 11 + 34)" show-overflow-tooltip>
          <template #default="{ $index }">{{ tableAttributes.cells[$index]?.get(column) || '—' }}</template>
        </ElTableColumn>
        <ElTableColumn prop="source.source_unit_text" label="单位" width="70" />
        <ElTableColumn label="需求量" width="88" align="right"><template #default="{ row }">{{ compactDecimal(row.source.required_quantity) }}</template></ElTableColumn>
        <ElTableColumn label="已采购" width="88" align="right"><template #default="{ row }">{{ compactDecimal(row.source.purchased_quantity) }}</template></ElTableColumn>
        <ElTableColumn label="剩余采购量" width="110" align="right" header-align="left">
          <template #default="{ row }">
            <PurchaseQuantitySources v-if="row.source.source_snapshot.source_contributions?.length > 1"
              :contributions="row.source.source_snapshot.source_contributions">
              {{ compactDecimal(row.source.remaining_purchase_quantity, '待核对') }}
            </PurchaseQuantitySources>
            <span v-else>{{ compactDecimal(row.source.remaining_purchase_quantity, '待核对') }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="供应商" width="178">
          <template #default="{ row }">
            <ElSelect :model-value="commonValue(row.members, 'supplier_id')" @update:model-value="updateTerms(row.members, 'supplier_id', $event)" class="line-field" filterable clearable :value-on-clear="null" aria-label="供应商"
              :placeholder="commonValue(row.members, 'supplier_id') === undefined ? '已分别填写' : '选择包材供应商'" :disabled="!canEditRow(row)">
              <ElOption v-for="supplier in supplierChoices" :key="supplier.id" :label="supplier.supplier_name" :value="supplier.id" />
            </ElSelect>
          </template>
        </ElTableColumn>
        <ElTableColumn label="唛头 / 印刷附件" width="180">
          <template #default="{ row }">
            <div v-for="task in row.tasks" :key="task.id" class="task-print">
              <span v-if="row.tasks.length > 1">{{ task.number }}</span>
              <PackagingPrintFiles :editable="canEditRow(row)" :selected="selectedPrintFiles(task.members)"
                @change="files => changePrintFiles(task.members, files)" />
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="采购交期" width="148">
          <template #default="{ row }">
            <ElDatePicker :model-value="commonValue(row.members, 'delivery_date') || ''" @update:model-value="updateTerms(row.members, 'delivery_date', $event)" class="line-field" type="date" value-format="YYYY-MM-DD" aria-label="采购交期"
              :placeholder="commonValue(row.members, 'delivery_date') === undefined ? '已分别填写' : '选择交期'" :disabled="!canEditRow(row)" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="实际采购数量" width="124">
          <template #default="{ row }">
            <ElInput v-if="row.tasks.length === 1" :model-value="taskQuantity(row.members)" @update:model-value="setTaskQuantity(row.members, $event)" class="line-field" inputmode="decimal" maxlength="24"
              aria-label="实际采购数量" placeholder="本批采购数量" :disabled="!canEditRow(row)" />
            <div v-else class="task-purchase-quantity">
              <ElInput :model-value="sumQuantities(row.members.map((member: PackagingLine) => member.actual_purchase_quantity || '0')) || ''"
                readonly aria-label="实际采购数量" />
              <ElPopover trigger="click" :width="290" placement="bottom">
                <template #reference><ElButton link type="primary" :disabled="!canEditRow(row)">按任务分批</ElButton></template>
                <label v-for="task in row.tasks" :key="task.id" class="task-quantity">{{ task.number }}
                  <ElInput :model-value="taskQuantity(task.members)" :aria-label="task.number + ' 本批采购数量'" inputmode="decimal" maxlength="24"
                    @update:model-value="setTaskQuantity(task.members, $event)" />
                </label>
              </ElPopover>
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="采购单价" width="112">
          <template #default="{ row }">
            <ElInput :model-value="commonValue(row.members, 'unit_price') || ''" @update:model-value="updateTerms(row.members, 'unit_price', $event)" class="line-field line-field--price" inputmode="decimal" maxlength="24"
              aria-label="采购单价" :placeholder="commonValue(row.members, 'unit_price') === undefined ? '已分别填写' : '请输入'" :disabled="!canEditRow(row)" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="采购金额（元）" min-width="124">
          <template #default="{ row }"><span class="amount-preview">{{ amountText(row) }}</span></template>
        </ElTableColumn>
        <ElTableColumn label="需求操作" width="96" align="center">
          <template #default="{ row }">
            <ElDropdown trigger="click" placement="bottom-end" :persistent="false" :disabled="!canEditRow(row)"
              @command="openRequirement($event.operation, $event.members)">
              <ElButton link type="primary" :disabled="!canEditRow(row)" :aria-label="`${row.task_number} ${row.material_name}的更多操作`">
                更多<ElIcon><ArrowDown /></ElIcon>
              </ElButton>
              <template #dropdown><ElDropdownMenu>
                <template v-for="task in row.tasks" :key="task.id">
                  <ElDropdownItem :command="{ operation: 'adjust', members: task.members }">{{ row.tasks.length > 1 ? task.number + ' · ' : '' }}调整包材</ElDropdownItem>
                  <ElDropdownItem :command="{ operation: 'skip', members: task.members }">{{ row.tasks.length > 1 ? task.number + ' · ' : '' }}无需采购</ElDropdownItem>
                </template>
              </ElDropdownMenu></template>
            </ElDropdown>
          </template>
        </ElTableColumn>
        <template #empty><div class="detail-empty"><strong>{{ emptyTableText }}</strong></div></template>
      </ElTable>
      <footer>
        <span v-if="quantityError" role="alert" class="packaging-form__error">{{ quantityError }}</span>
        <span>已完整填写 {{ completeLineCount }} 项</span>
        <span v-if="savedDrafts.length">已保存 {{ savedDrafts.length }} 张供应商草稿</span>
      </footer>
    </section>

    <section class="summary-card">
      <div class="summary-counts">
        <span>采购明细 <strong>{{ pricedMaterials.length }}</strong> 项</span>
        <span>·</span>
        <span>已选供应商 <strong>{{ supplierCount }}</strong> 家</span>
      </div>
      <div class="summary-actions">
        <div class="summary-total"><span>采购总金额</span><strong>{{ totalAmount }}</strong></div>
        <ElButton v-if="confirmed" type="primary" @click="showSupplierSheets">查看本批供应商采购表</ElButton>
        <template v-else>
          <ElDropdown trigger="click" placement="top-end" :disabled="!canEdit || !!quantityError || !draftSuppliers.length" @command="openReview('save', $event)">
            <ElButton plain type="primary" :disabled="!canEdit || !!quantityError || !draftSuppliers.length">
              按供应商保存草稿<ElIcon><ArrowDown /></ElIcon>
            </ElButton>
            <template #dropdown>
              <ElDropdownMenu>
                <ElDropdownItem v-for="supplier in draftSuppliers" :key="supplier.id" :command="supplier.id">{{ supplier.supplier_name }}</ElDropdownItem>
              </ElDropdownMenu>
            </template>
          </ElDropdown>
          <ElButton type="primary" :disabled="!canEdit || !!quantityError || (!savedDrafts.length && !readyRows.length)" @click="openReview('confirm')">
            统一确认采购<img class="purchase-icon" :src="rightIcon" alt="" />
          </ElButton>
        </template>
      </div>
    </section>

    <PackagingRequirementDialog v-if="requirement" v-bind="requirement" :groups="requirementGroups" :source-groups="groups"
      :page-group-ids="groupIds" :session-id="sessionId" :etag="etag" @close="requirement = null" @saved="applyRequirement" />
    <AppWindowDialog v-if="review" :model-value="true" :title="review.action === 'save' ? '保存供应商采购草稿' : '统一确认包材采购'"
      :width="1480" :min-width="288" :auto-max-height-ratio="0.9" :minimizable="false" :show-close="!busy && !review.uncertain"
      :close-on-click-modal="false" :close-on-press-escape="!busy && !review.uncertain"
      @update:model-value="value => { if (!value && !busy && !review?.uncertain) review = null }">
      <div v-if="review.rows.length" class="packaging-form__review-frame">
        <table class="packaging-form__review">
          <thead><tr><th scope="col">生产任务单号</th><th scope="col">物料信息</th><th scope="col">规格</th><th scope="col">颜色</th>
            <th v-for="column in reviewAttributes.columns" :key="column" scope="col">{{ column }}</th>
            <th scope="col">单位</th><th scope="col">供应商</th><th scope="col">采购数量</th>
            <th scope="col">采购单价</th><th scope="col">采购交期</th>
          </tr></thead>
          <tbody>
            <tr v-for="(row, index) in review.rows" :key="row.purchase_group_line_id">
              <td class="packaging-form__review-value">{{ row.task_number }}</td><td :title="materialAttributeText(row.source.source_snapshot)">{{ purchaseMaterialName(row.source.source_snapshot, row.material_name) }}</td>
              <td>{{ purchaseMaterialSpecification(row.source.source_snapshot) }}</td><td>{{ purchaseMaterialColor(row.source.source_snapshot) }}</td>
              <td v-for="column in reviewAttributes.columns" :key="column">{{ reviewAttributes.cells[index]?.get(column) || '—' }}</td>
              <td class="packaging-form__review-value">{{ row.source.source_unit_text }}</td><td>{{ supplierNames.get(row.supplier_id!) }}</td>
              <td class="packaging-form__review-value">{{ row.actual_purchase_quantity }}</td>
              <td class="packaging-form__review-value">{{ row.unit_price }}</td>
              <td class="packaging-form__review-value">{{ row.delivery_date }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <ul v-if="review.action === 'confirm' && savedDrafts.length" class="packaging-form__drafts">
        <li v-for="order in savedDrafts" :key="order.id">{{ order.taskNumber }} · {{ order.order_number }} · {{ order.suppliers.join('、') }} · {{ order.line_count }} 项</li>
      </ul>
      <p v-if="review.error" class="packaging-form__error" role="alert">{{ review.error }}</p>
      <template #footer>
        <ElCheckbox v-if="review.action === 'confirm'" v-model="review.publishSheets" class="publish-choice"
          :disabled="busy || review.uncertain">确认后直接发布采购表</ElCheckbox>
        <ElButton :disabled="busy || review.uncertain" @click="review = null">返回修改</ElButton>
        <ElButton type="primary" :loading="busy" @click="submitReview">{{ review.action === 'save' ? '保存草稿' : review.publishSheets ? '确认并发布' : '确认采购' }}</ElButton>
      </template>
    </AppWindowDialog>
  </section>
  <ElEmpty v-else description="当前账号没有办理包材采购权限" />
</template>

<style scoped lang="scss">
@use '@/styles/crm/tokens' as crm;
@use '@/styles/theme/detail' as detail;

.purchase-form-page {
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  width: 100%;
  height: 100%;
  min-width: 0;
  min-height: 0;
  padding: 0;
  color: crm.$crm-text-primary;
  background: transparent;
  font: 14px/1.5 crm.$crm-font-body;
}
.purchase-form-page :deep(.el-button > span) { display: inline-flex; align-items: center; gap: 10px; }
.purchase-form-page > :deep(.el-alert) { flex: none; margin-bottom: 10px; }
.purchase-icon { width: 16px; height: 16px; flex: none; }
.page-heading {
  flex: none; min-height: 50px; display: flex; flex-wrap: wrap; align-items: center;
  justify-content: space-between; gap: 14px; margin-bottom: 14px;
}
.page-heading h1 { margin: 0; font: 700 38px/50px crm.$crm-font-display; letter-spacing: -1px; }
.page-actions { display: flex; gap: 18px; }
.page-actions :deep(.el-button) { width: 128px; margin: 0; }

.detail-card, .summary-card { @include detail.surface; }
.detail-card { flex: 1; min-height: 220px; display: flex; flex-direction: column; overflow: hidden; margin-bottom: 14px; }
.detail-card > header {
  display: flex; flex: none; min-height: 52px; flex-wrap: wrap; align-items: center;
  justify-content: space-between; padding: 8px 12px; gap: 10px;
}
.detail-title-context, .detail-header-actions { display: flex; align-items: center; gap: 12px; }
.detail-title-context h2 { margin: 0; font-size: 20px; line-height: 28px; white-space: nowrap; }
.detail-title-context > span { color: crm.$crm-text-secondary; font-size: 13px; }
.detail-header-actions { margin-left: auto; flex-wrap: wrap; gap: 10px; }
.bulk-field { display: flex; align-items: center; gap: 8px; white-space: nowrap; font-size: 13px; }
.bulk-field--task :deep(.el-select) { width: min(330px, 66vw); }
.bulk-field--batch-type :deep(.el-select) { width: 108px; }
.publish-choice { margin-right: auto; }
.bulk-field--supplier :deep(.el-select) { width: 218px; }
.bulk-field--date :deep(.el-date-editor) { width: 220px; }
.detail-card > footer {
  flex: 0 0 48px; display: flex; align-items: center; justify-content: space-between;
  gap: 20px; padding: 0 18px; color: crm.$crm-text-secondary; font-size: 13px; border-top: 1px solid crm.$crm-border-subtle;
}
.detail-empty { min-height: 200px; display: grid; place-content: center; padding: 24px; }
.task-quantity { display: grid; grid-template-columns: 1fr 110px; gap: 8px; align-items: center; margin: 5px 0; }
.task-purchase-quantity, .task-print { display: grid; grid-template-columns: minmax(0, 1fr); gap: 2px; padding: 4px 0; }
.task-print { white-space: normal; overflow-wrap: anywhere; }
.detail-empty strong { font-size: 18px; color: crm.$crm-text-primary; }

.purchase-lines { flex: 1 1 0; width: 100%; min-height: 0; }
.purchase-form-page .purchase-lines :deep(.el-table__header th.el-table__cell) { height: 40px !important; }
.purchase-form-page .purchase-lines :deep(.el-table__header th:not(:last-child)),
.purchase-form-page .purchase-lines :deep(.el-table__body td:not(:last-child)) { border-right: 1px solid var(--erp-table-grid); }
.purchase-form-page .purchase-lines :deep(.el-table__body td.el-table__cell) { padding: 0 !important; }
.purchase-lines :deep(.el-table__inner-wrapper::before), .purchase-lines :deep(.el-table__inner-wrapper::after) { display: none; }
.purchase-lines :deep(.el-scrollbar__wrap) { overscroll-behavior-y: contain; }
.purchase-lines :deep(.el-table__body tr:last-child td) { border-bottom: 0; }
.purchase-lines :deep(th:first-child .cell), .purchase-lines :deep(td:first-child .cell) { padding: 0 8px !important; }
.purchase-lines :deep(th .cell) { white-space: nowrap; }
.purchase-lines :deep(.line-field) { display: flex; align-items: center; width: 100%; min-height: 39px; }
.line-field :deep(.el-input__wrapper) { padding: 1px 13px; font-size: 12px; }
.line-field--price :deep(.el-input__wrapper) { padding: 1px 8px; }
.primary-cell { font-size: 13px; font-weight: 500; }
.amount-preview { font-size: 14px; font-variant-numeric: tabular-nums; }

.summary-card { flex: none; min-height: 72px; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 14px; padding: 14px 16px; }
.summary-counts, .summary-actions { display: flex; align-items: center; gap: 14px; }
.summary-counts { font-size: 16px; font-weight: 500; white-space: nowrap; }
.summary-counts strong { margin: 0 6px; color: crm.$crm-primary; font-weight: 500; }
.summary-actions { flex-wrap: wrap; }
.summary-total { display: flex; align-items: center; gap: 18px; padding-left: 40px; border-left: 1px solid crm.$crm-border-default; white-space: nowrap; }
.summary-total strong { min-width: 170px; color: crm.$crm-primary; font-size: 28px; }
.packaging-form__error { margin: 0; color: var(--el-color-danger); }
.packaging-form__review-frame { min-width: 940px; border: 1px solid crm.$crm-border-subtle; border-radius: 6px; }
.packaging-form__review { width: 100%; border-spacing: 0; font-size: 14px; line-height: 1.5; }
.packaging-form__review :is(th, td) { padding: 9px 12px; text-align: left; border-bottom: 1px solid crm.$crm-border-subtle; }
.packaging-form__review th { position: sticky; top: 0; z-index: 1; background: crm.$crm-color-subtle; white-space: nowrap; }
.packaging-form__review td { overflow-wrap: anywhere; }
.packaging-form__review tr:last-child td { border-bottom: 0; }
.packaging-form__review-value { white-space: nowrap; font-variant-numeric: tabular-nums; }
.packaging-form__drafts { padding-left: 20px; }

@media (max-width: 980px) {
  .detail-header-actions { margin-left: 0; }
  .summary-total { padding-left: 0; border-left: 0; }
}
</style>
