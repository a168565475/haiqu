<script setup lang="ts">
import { computed, nextTick, onMounted, ref, shallowReactive, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { AxiosError, isCancel } from 'axios'
import { ElMessage, type SelectInstance } from 'element-plus'
import { ArrowLeft, Document, Refresh } from '@element-plus/icons-vue'
import { focusTableInputBelow } from '@/utils/tableInputFocus'
import CutPiecePicker from '@/components/common/CutPiecePicker.vue'
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue'
import SewingColorQuantities from '@/components/workshop/SewingColorQuantities.vue'
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage'
import { useReceiptFocus } from '@/composables/useReceiptSets'
import { receiptColorDraft, receiptLineUnit as lineUnit, receiptPieceChoices, receiptQuantityError as quantityError,
  type ReceiptDraft, type ReceiptInputLine } from '@/composables/useSemiReceiptColors'
import MetalReceiptTable from '@/components/inventory/MetalReceiptTable.vue'
import ReceiptSetInput from '@/components/inventory/ReceiptSetInput.vue'
import ReceiptQuantityInput from '@/components/inventory/ReceiptQuantityInput.vue'
import { fetchReceiptPreview, confirmInternalReceipt } from '@/api/internalReceipts'
import type { ReceiptPayload, ReceiptProduct } from '@/types/internalReceipt'
import { commonReceiptZones, directReceiptTitle, internalReceiptTitle, receiptPendingKey } from '@/utils/internalReceipt'
import DirectReceiptZoneFields from './DirectReceiptZoneFields.vue'
import '@/styles/metalInternalReceipt.scss'

const props = defineProps<{ choices?: ReceiptProduct[]; sourceId?: string; category?: 'CUTTING' | 'SEWING'; warehouseDirect?: boolean }>()
const route = useRoute(), router = useRouter()
const initialId = props.sourceId ?? String(route.query.schedule_product_id ?? '')
const sourceCategory = props.category ?? String(route.query.plan_category)
const title = props.warehouseDirect ? directReceiptTitle(sourceCategory) : internalReceiptTitle(sourceCategory)
const isCutting = sourceCategory === 'CUTTING'
const categoryLabel = isCutting ? '裁剪' : '车缝'
const loading = ref(false), saving = ref(false), error = ref('')
const previewReady = ref(false)
const receiptDate = ref('')
const pending = ref<{payload: ReceiptPayload; etag: string} | null>(null)
const cache = shallowReactive(new Map<string, ReceiptDraft>())
const stale = new Set<string>()
const ids = ref(initialId ? [initialId] : [])
const picking = ref([...ids.value])
const changed = computed(() => picking.value.join() !== ids.value.join())
const drafts = computed(() => ids.value.flatMap(id => cache.get(id) || []))
const sewingZone = ref('')
const sharedPlacement = computed(() => {
  const original = pending.value?.payload
  // 旧请求可能已经按不同库区提交。核对时只读展示原记录，不能替换原库区。
  return props.warehouseDirect && !isCutting && !original?.other_products?.some(item => item.zone_id !== original.zone_id)
})
const sewingZones = computed(() => commonReceiptZones(drafts.value.map(draft => draft.preview.zones)))
watch([drafts, sewingZone, sharedPlacement], ([selected, zone, shared]) => {
  if (!shared || pending.value) return
  for (const draft of selected) draft.zoneId = zone
})
const preview = computed(() => drafts.value[0]?.preview ?? null)
const multi = computed(() => ids.value.length > 1)
const filled = computed(() => drafts.value.filter(draft => draft.entry.lines.length))
const invalidDraft = computed(() => drafts.value.find(draft => draft.invalid))
const entryLines = computed(() => drafts.value.flatMap(draft => draft.lines))
const remarkId = ref(initialId)
const remark = computed({
  get: () => cache.get(remarkId.value)?.remark || '',
  set: value => { const draft = cache.get(remarkId.value); if (draft) draft.remark = value },
})
const colorSelect = ref<SelectInstance>()
const colorInput = ref<InstanceType<typeof SewingColorQuantities>>()
const colorOptions = computed(() => {
  const rows = props.choices || []
  const multipleProducts = new Set(rows.map(row => row.product.product_name)).size > 1
  const color = (row: ReceiptProduct) => row.product.color_name || row.product.color_code || '未填颜色'
  return rows.map(row => {
    const repeated = rows.some(other => other.id !== row.id && color(other) === color(row))
    const label = [color(row), (multipleProducts || repeated) && row.product.product_name,
      repeated && row.product.material, repeated && (row.product.specification_display || row.product.specification),
      repeated && `第${row.line_number}行`].filter(Boolean).join(' · ')
    const name = repeated ? `${color(row)} · 第${row.line_number}行` : label
    return { id: row.id, name, label: `${label} · ${row.planned_quantity.toLocaleString('zh-CN')} ${row.unit_name}` }
  })
})
const colors = computed(() => new Map(ids.value.map(id => [id, colorOptions.value.find(option => option.id === id)?.name || ''])))
const orderCounts = computed(() => new Map(drafts.value.map(draft => [draft.id, draft.preview.order_quantity])))
const units = computed(() => new Map(ids.value.map(id => [id, '套'])))
const counts = computed(() => Object.fromEntries(drafts.value.map(draft => [draft.id, draft.setCount])))
const disabledIds = computed(() => new Set(drafts.value.filter(draft => !draft.canFillSets).map(draft => draft.id)))
const invalidColor = computed(() => colors.value.get(invalidDraft.value?.id || ''))
const { workspace, focusEntry } = useReceiptFocus()
function firstQuantity() {
  return workspace.value?.querySelector<HTMLInputElement>('.d1-lines tbody input:enabled') || undefined
}
let pendingOwner = initialId
const pendingKey = () => receiptPendingKey(pendingOwner, sourceCategory, props.warehouseDirect)
const owned = useIdentityOwnedStorage({ storage: 'session', key: uid => `${pendingKey()}:user:${uid}`, legacyKeys: () => [pendingKey()] })
const storageBlocked = ref(false)
let pendingRaw: string | null = null
function checkStorage(): boolean {
  if (!owned.isCurrent()) { storageBlocked.value = true; error.value = '身份尚未核验或已变化，请核验身份后重新打开本页。'; return false }
  try {
    if (owned.legacyExists()) { storageBlocked.value = true; error.value = '发现历史无主待核对记录，已原样隔离保留并暂停新提交。请联系管理员人工核对，不能认领或删除后重试。'; return false }
    return !storageBlocked.value
  } catch { storageBlocked.value = true; error.value = '浏览器无法读取待核对记录，请联系管理员人工核对，暂勿提交。'; return false }
}
function consumePending(): boolean {
  try {
    if (pendingRaw === null || !owned.removeIfUnchanged(pendingRaw)) throw Error('pending changed')
    pending.value = null; pendingRaw = null; pendingOwner = ids.value[0] || initialId; return true
  } catch { storageBlocked.value = true; error.value = '待核对记录已变化或无法更新，已保留记录并暂停提交，请联系管理员人工核对。'; return false }
}
const locked = computed(() => storageBlocked.value || !owned.isCurrent() || saving.value || loading.value || !!pending.value)
const pieceDraft = ref<Set<string> | null>(null)
const choicesByPiece = computed(() => receiptPieceChoices(drafts.value))
const canPickPieces = computed(() => choicesByPiece.value.size > 1 && previewReady.value && !locked.value)
const pieceGroups = computed(() => {
  const groups = new Map<string, { key: string; rows: ReceiptInputLine[] }[]>()
  for (const [key, rows] of choicesByPiece.value) {
    const parent = rows[0]!.parent_part_name || ''
    const group = groups.get(parent) || []
    group.push({ key, rows })
    groups.set(parent, group)
  }
  return Array.from(groups, ([parent, group]) => ({
    parent, choices: group.map(item => {
      const { part_name, specification, material, color } = item.rows[0]!.attributes
      const peers = group.filter(other => other.rows[0]!.attributes.part_name === part_name)
      const label = peers.length === 1 ? part_name
        : [part_name, specification, material, color, `第${peers.indexOf(item) + 1}项`].filter(Boolean).join(' · ')
      const selected = item.rows.filter(row => pieceDraft.value?.has(row.rowKey)).length
      return { key: item.key, label, checked: selected === item.rows.length, partial: selected > 0 && selected < item.rows.length,
        bomCount: item.rows.length }
    }),
  }))
})
const pickedPieceCount = computed(() => pieceGroups.value.reduce((count, group) =>
  count + group.choices.filter(choice => choice.checked || choice.partial).length, 0))
function openPieces() {
  if (canPickPieces.value) pieceDraft.value = new Set(entryLines.value.map(row => row.rowKey))
}
function togglePiece(key: string, checked: boolean) {
  for (const row of choicesByPiece.value.get(key) || []) {
    if (checked) pieceDraft.value?.add(row.rowKey)
    else pieceDraft.value?.delete(row.rowKey)
  }
}
async function focusCounts() {
  await nextTick()
  if (locked.value || !previewReady.value || !workspace.value?.isConnected) return
  if (multi.value && drafts.value.some(draft => draft.canFillSets && !draft.setCount)) await colorInput.value?.focusEntry()
  else await focusEntry()
}
function applyPieces() {
  if (!canPickPieces.value || !pieceDraft.value) return
  for (const draft of drafts.value) draft.selectPieces(pieceDraft.value)
  pieceDraft.value = null
  void focusCounts()
}
function changeCounts(next: Record<string, string>) {
  for (const draft of drafts.value) {
    const value = next[draft.id]
    if (value !== undefined && draft.setCount !== value && draft.canFillSets) draft.changeSets(value)
  }
}
const number = (value: string) => Number(value).toLocaleString('zh-CN')
function total(entries: [string, string][]) {
  const totals = new Map<string, number>()
  for (const [unit, value] of entries) totals.set(unit, (totals.get(unit) || 0) + Number(value))
  return [...totals].map(([unit, quantity]) => `${quantity.toLocaleString('zh-CN')} ${unit}`.trim()).join('、')
}
const quantityTotal = computed(() => total(entryLines.value.filter(row => Number(row.quantity) > 0)
  .map(row => [lineUnit(row), row.quantity])) || '0')
const info = computed(() => [
  ['生产任务单号', preview.value?.production_order || props.choices?.[0]?.task_number],
  ['产品名称', [...new Set(preview.value ? drafts.value.map(d => d.preview.product) : props.choices?.map(row => row.product.product_name))].join('、')],
  ['工序', categoryLabel], ['订单数量', total(drafts.value.map(d => [props.choices?.find(row => row.id === d.id)?.unit_name || '', d.preview.order_quantity])) || '—'],
  ['入库来源', `厂内${categoryLabel}`],
])
const columns = computed(() => [
  ...(multi.value ? [{ key: 'productColor', label: '产品颜色', width: 120 }] : []),
  { key: 'part', label: isCutting ? '裁片' : '部位', width: 110 }, { key: 'material', label: '材质', width: 90 },
  { key: 'specification', label: '规格', width: 140 }, { key: 'color', label: '颜色', width: 100 },
  { key: 'stage', label: '加工阶段', width: 100 }, { key: 'unit', label: '单位', width: 60 },
  { key: 'usage', label: '单个用量', width: 100, num: true },
  { key: 'required', label: '应入库', width: 100, num: true },
  { key: 'received', label: '已入库', width: 100, num: true },
  { key: 'can_receive', label: '剩余可入', width: 100, num: true },
  { key: 'quantity', label: '本次入库', width: 188 },
])
function resetQuantities() {
  if (saving.value || pending.value) return
  for (const draft of drafts.value) draft.reset()
}
function errorText(cause:unknown) {
  if (cause instanceof AxiosError) return cause.response?.data?.error?.message || '请求未完成，请重试。'
  return '页面加载失败，请重试。'
}
async function load(refresh = true) {
  if (!ids.value.length || !checkStorage() || loading.value) return
  loading.value = true; previewReady.value = false; error.value = ''
  const requested = ids.value.filter(id => refresh || stale.has(id) || !cache.has(id))
  // 更新失败的款色必须重新取额度，其他款色的手填数仍保留。
  for (const id of requested) stale.add(id)
  try {
    owned.assertCurrent()
    const data = await Promise.all(requested.map(id => props.warehouseDirect
      ? fetchReceiptPreview(id, sourceCategory, true) : fetchReceiptPreview(id, sourceCategory)))
    owned.assertCurrent()
    if (data.some((row, i) => row.schedule_product_id !== requested[i] || row.plan_category !== sourceCategory)) {
      error.value = '入库预览与当前款色不符，请刷新后重试。'
      return
    }
    const payload = pending.value?.payload
    for (const row of data) {
      const id = row.schedule_product_id
      const saved = payload && [{ ...payload, etag: pending.value!.etag }, ...payload.other_products || []]
        .find(entry => entry.schedule_product_id === id)
      const draft = receiptColorDraft(row, !!props.warehouseDirect, saved, () => !!pending.value)
      const previous = cache.get(id)
      if (!saved && previous) {
        draft.remark = previous.remark
        draft.zoneId = previous.zoneId
        draft.selectPieces(new Set(previous.lines.map(line => line.rowKey)))
      }
      cache.set(id, draft)
      stale.delete(id)
      receiptDate.value ||= row.receipt_date
    }
    if (!pending.value && choicesByPiece.value.size === 1) {
      for (const draft of drafts.value) draft.selectPieces(new Set(draft.pieces.map(row => row.rowKey)))
    }
    previewReady.value = true
  } catch (cause) { if (isCancel(cause) || !owned.isCurrent()) return; error.value = errorText(cause) }
  finally { if (owned.isCurrent()) loading.value = false }
}
async function applyColors() {
  if (!changed.value || locked.value) return
  ids.value = [...picking.value]
  if (!ids.value.includes(remarkId.value)) remarkId.value = ids.value[0] || ''
  pieceDraft.value = null
  error.value = ''
  if (!ids.value.length) return
  pendingOwner = ids.value[0]!
  await load(false)
  if (!previewReady.value || locked.value) return
  if (canPickPieces.value && drafts.value.some(draft => draft.pieces.length && !draft.pieceIds.size)) openPieces()
  else await focusCounts()
}
function pickColors(values: string[]) {
  if (locked.value) return
  picking.value = values
  // 从已收起的选择框删除标签时，不会再触发收起事件。
  if (!colorSelect.value?.expanded) void applyColors()
  else if (values.length === props.choices?.length) colorSelect.value.toggleMenu()
}
async function submit() {
  if (changed.value || pieceDraft.value || !checkStorage() || loading.value || saving.value) return
  if (!pending.value) {
    if (!preview.value || !previewReady.value) return
    if (invalidDraft.value) {
      if (props.warehouseDirect && invalidDraft.value.entry.lines.length && !invalidDraft.value.entry.zone_id) {
        error.value = sharedPlacement.value ? '请选择入库仓库和库区。' : `请为${invalidColor.value || '当前款色'}选择入库仓库和库区。`
        return
      }
      const line = entryLines.value.find(quantityError)
      error.value = `${line?.attributes.part_name || invalidColor.value || '当前款色'}：本次入库须为非负整数，且不能超过剩余可入数量。`
      return
    }
    error.value = ''
    if (!receiptDate.value) { error.value = '请选择收货日期。'; return }
    const [first, ...others] = filled.value.map(({ entry }) => ({ ...entry, remark: entry.remark.trim() }))
    if (!first) { error.value = '请至少填写一项大于 0 的本次入库数量。'; return }
    const original = { etag: first.etag, payload: { request_id: crypto.randomUUID(),
      schedule_product_id: first.schedule_product_id, plan_category: preview.value.plan_category,
      receipt_date: receiptDate.value, remark: first.remark, lines: first.lines,
      ...(props.warehouseDirect ? { zone_id: first.zone_id } : {}),
      ...(others.length ? { other_products: others } : {}),
    } }
    try {
      // 停在空白颜色也可交仓，未确认请求始终挂在实际提交的第一款下。
      for (const entry of [...others, first]) {
        pendingOwner = entry.schedule_product_id
        if (!checkStorage() || owned.read() !== null) throw Error('existing pending')
      }
      const raw = JSON.stringify(original); owned.write(raw); pendingRaw = raw; pending.value = original
    } catch { storageBlocked.value = true; error.value = '无法保存提交编号或已有待核对记录，请重新打开本页核对，暂勿提交。'; return }
  }
  error.value = ''
  saving.value = true
  try {
    owned.assertCurrent()
    if (owned.read() !== pendingRaw) { storageBlocked.value = true; error.value = '待核对记录已变化，请重新打开本页并联系管理员人工核对。'; return }
    const { payload, etag } = pending.value!
    const result = props.warehouseDirect
      ? await confirmInternalReceipt(payload, etag, true)
      : await confirmInternalReceipt(payload, etag)
    owned.assertCurrent()
    if (!consumePending()) return
    for (const draft of drafts.value) { draft.reset(); draft.remark = '' }
    for (const id of cache.keys()) if (!ids.value.includes(id)) cache.delete(id)
    ElMessage.success(`${props.warehouseDirect ? '已入库' : '已提交待入库'}：${result.receipt_number}`)
    if (props.warehouseDirect) void router.push({ name: 'semi-receipt-records' })
    await load()
  } catch (cause) {
    if (isCancel(cause) || !owned.isCurrent()) return
    const status = cause instanceof AxiosError ? cause.response?.status : undefined
    const code = cause instanceof AxiosError ? cause.response?.data?.error?.code : undefined
    if (status && ([400, 412, 428].includes(status) || (status === 409 && ['RECEIPT_REQUEST_DELETED', 'DATABASE_MIGRATION_REQUIRED'].includes(code ?? '')))) {
      if (!consumePending()) return
      error.value = errorText(cause)
      if (status === 412) error.value += ' 请刷新后重新填写。'
    } else error.value = '提交结果尚未确认。请点击“核对本次提交”，使用原请求核对，避免重复入库。'
  } finally { if (owned.isCurrent()) saving.value = false }
}
onMounted(async () => {
  if (!initialId) {
    await nextTick()
    const select = colorSelect.value
    if (select && workspace.value?.isConnected && owned.isCurrent() && props.choices && props.choices.length > 1) {
      select.focus()
      if (!select.expanded) select.toggleMenu()
    }
    return
  }
  if (!checkStorage()) return
  try {
    const saved = owned.read()
    if (saved !== null) {
      pendingRaw = saved
      const original = JSON.parse(saved) as { payload: ReceiptPayload; etag: string }
      const payload = original?.payload
      if (!payload?.request_id || !original.etag || payload.schedule_product_id !== initialId
        || payload.plan_category !== sourceCategory || !Array.isArray(payload.lines)) throw new Error('未确认请求格式不完整')
      const others = payload.other_products
      if (others !== undefined && (sourceCategory === 'METAL' || !Array.isArray(others) || !others.length
        || !others.every(row => row?.schedule_product_id && row.etag && Array.isArray(row.lines) && row.lines.length)
        || new Set([initialId, ...others.map(row => row.schedule_product_id)]).size !== others.length + 1)) {
        throw new Error('多款入库请求格式不完整')
      }
      if (props.warehouseDirect && (!payload.zone_id || others?.some(row => !row.zone_id))) throw new Error('缺少入库库区')
      pending.value = original
      sewingZone.value = payload.zone_id || ''
      ids.value = [initialId, ...(others || []).map(row => row.schedule_product_id)]
      picking.value = [...ids.value]
      receiptDate.value = payload.receipt_date
    }
  }
  catch { storageBlocked.value = true; error.value = '本地待核对请求记录无法读取，已保留并暂停新提交，请联系管理员人工核对。'; return }
  await load()
  if (!previewReady.value || pending.value) return
  if (canPickPieces.value) openPieces()
  else await focusCounts()
})
</script>

<template>
  <section class="sewing-receipt-page erp-glass-form" v-loading="loading">
    <header class="page-heading"><div class="title-row"><h1>{{ title }}</h1><span class="status info">厂内{{ categoryLabel }}</span></div><ElButton :icon="Document" :disabled="saving" @click="router.push({name:'semi-receipt-records'})">入库记录</ElButton></header>
    <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <template v-if="preview || choices?.length">
      <section class="panel d1-context"><div class="info-grid"><div v-for="[label, value] in info" :key="label" class="info-cell"><span>{{ label }}</span><strong :title="value || '—'">{{ value || '—' }}</strong></div></div></section>
      <section ref="workspace" class="panel d1-workspace">
        <div class="field-grid d1-fields erp-flat-form">
          <div class="receipt-color-fields" @keydown.down.enter="focusTableInputBelow($event, '.d1-set-input input', firstQuantity)">
            <label v-if="choices?.length" class="form-field required"><span>颜色</span>
              <ElSelect ref="colorSelect" :model-value="picking" multiple collapse-tags collapse-tags-tooltip filterable
                :reserve-keyword="false" default-first-option aria-label="入库颜色" placeholder="请选择颜色"
                :disabled="choices.length === 1 || locked || !!pieceDraft" @change="pickColors" @visible-change="!$event && applyColors()">
                <ElOption v-for="option in colorOptions" :key="option.id" :value="option.id" :label="option.name">
                  <span class="receipt-color-option"><span>{{ option.label }}</span>
                    <small v-if="cache.get(option.id)?.invalid">待修改</small>
                    <small v-else-if="cache.get(option.id)?.entry.lines.length">已填写</small>
                  </span>
                </ElOption>
                <template #footer><ElButton type="primary" link @click="colorSelect?.toggleMenu()">完成选择</ElButton></template>
              </ElSelect>
            </label>
            <SewingColorQuantities v-if="multi && drafts.length === ids.length" ref="colorInput"
              :group="isCutting ? '裁片入库' : '车缝入库'" :colors="colors" :units="units" :order-counts="orderCounts" :model-value="counts"
              :disabled="!previewReady || locked || !!pieceDraft || changed" :disabled-ids="disabledIds"
              @update:model-value="changeCounts" />
            <ReceiptSetInput v-else :model-value="drafts[0]?.setCount || ''" :error="drafts[0]?.setError || ''"
              :disabled="!drafts[0]?.canFillSets || !previewReady || locked || !!pieceDraft || changed"
              @update:model-value="drafts[0]?.changeSets($event)" />
          </div>
          <label class="form-field required"><span>收货日期</span><ElDatePicker v-model="receiptDate" type="date" value-format="YYYY-MM-DD" format="YYYY-MM-DD" popper-class="schedule-date-popper" aria-label="收货日期" :disabled="!preview || locked" /></label>
          <label class="form-field"><span>入库人</span><ElInput :model-value="preview?.actor" disabled aria-label="入库人" /></label>
          <DirectReceiptZoneFields v-if="sharedPlacement && drafts.length" v-model="sewingZone"
            :zones="sewingZones" :disabled="locked || changed" />
          <template v-else-if="warehouseDirect">
            <div v-for="draft in drafts" :key="draft.id" class="receipt-color-zones">
              <strong v-if="multi" :title="colors.get(draft.id)">{{ colors.get(draft.id) }}</strong>
              <DirectReceiptZoneFields v-model="draft.zoneId" :zones="draft.preview.zones" :disabled="locked" />
            </div>
          </template>
          <div class="d1-actions">
            <ElButton v-if="isCutting" type="primary" plain :disabled="!canPickPieces || !!pieceDraft || changed" @click="openPieces">选择裁片</ElButton>
            <ElButton class="d1-refresh" :icon="Refresh" :disabled="!ids.length || locked || !!pieceDraft || changed" @click="load()">刷新</ElButton>
          </div>
        </div>
        <div class="d1-entry">
        <CutPiecePicker v-if="pieceDraft && canPickPieces" title="选择裁片" :summary="`已选 ${pickedPieceCount} 项`"
          :product-count="ids.length" :groups="pieceGroups" auto-focus @toggle="togglePiece" @cancel="pieceDraft = null" @confirm="applyPieces" />
        <MetalReceiptTable :columns="columns" :rows="entryLines" :inert="pieceDraft ? true : undefined" row-key="rowKey" class="erp-table-editor d1-lines" @keydown.down.enter="focusTableInputBelow" :empty="!ids.length ? '请先选择颜色' : !preview ? '' : canPickPieces ? '请选择本次入库的裁片' : isCutting ? '暂无可入库裁片' : '暂无可入库部位'">
          <template #cell-productColor="{ row }"><span class="cell-text" :title="colors.get(row.productId)">{{ colors.get(row.productId) }}</span></template>
          <template #cell-part="{ row }"><ProcessingMaterialDetails :materials="row"><strong class="cell-text" :title="row.attributes.part_name">{{ row.attributes.part_name }}</strong></ProcessingMaterialDetails></template>
          <template #cell-material="{ row }"><span class="cell-text" :title="row.attributes.material">{{ row.attributes.material || '—' }}</span></template>
          <template #cell-specification="{ row }"><span class="cell-text" :title="row.attributes.specification">{{ row.attributes.specification || (row.attributes.tube_diameter ? `${row.attributes.tube_diameter}×${row.attributes.tube_thickness}×${row.attributes.cutting_length_mm}mm` : '—') }}</span></template>
          <template #cell-color="{ row }"><span class="cell-text" :title="row.attributes.color">{{ row.attributes.color || '—' }}</span></template>
          <template #cell-unit="{ row }">{{ lineUnit(row) }}</template>
          <template #cell-usage="{ row }">{{ row.usage ? number(row.usage) : '—' }}</template>
          <template #cell-required="{ row }">{{ number(row.required) }}</template>
          <template #cell-received="{ row }">{{ number(row.received) }}</template>
          <template #cell-can_receive="{ row }"><strong :class="Number(row.can_receive) > 0 ? 'brand' : 'muted'" :title="`应入库 ${row.required} ${lineUnit(row)}，累计已入库 ${row.received} ${lineUnit(row)}；剩余可入已扣车间直发及待发预留`">{{ number(row.can_receive) }}</strong></template>
          <template #cell-quantity="{ row }">
            <ReceiptQuantityInput v-model="row.quantity" type="number" :min="0" step="1" :max="row.can_receive"
              :aria-label="`${multi ? colors.get(row.productId) : ''}${row.attributes.part_name}本次入库`" :error="pending ? '' : quantityError(row)"
              :placeholder="Number(row.can_receive) ? '填写数量' : '暂无可入数量'" :disabled="locked || changed || Number(row.can_receive) <= 0">
              <template #suffix><span class="d1-unit">{{ lineUnit(row) }}</span></template>
            </ReceiptQuantityInput>
          </template>
        </MetalReceiptTable>
        </div>
      </section>
    </template>
    <section v-else class="panel d1-fallback"><ElSkeleton v-if="loading" :rows="9" animated /><template v-else><ElEmpty :description="error || '入库资料读取失败，请重试'" /><ElButton :icon="Refresh" @click="load()">重新加载</ElButton></template></section>
    <footer class="footer-bar">
      <div>
        <template v-if="pending?.payload.other_products?.length">待核对 {{ 1 + pending.payload.other_products.length }} 款色</template>
        <template v-else>本次入库 <strong>{{ quantityTotal }}</strong>
          <span v-if="choices && choices.length > 1" class="muted"> · 已填 {{ filled.length }} / {{ ids.length || choices.length }} 款色</span>
          <span v-else class="muted"> · {{ filled[0]?.entry.lines.length || 0 }} 种{{ isCutting ? '裁片' : '部位' }}</span>
        </template>
        <small v-if="sharedPlacement && previewReady && drafts.length && !sewingZones.length" class="receipt-color-error">所选颜色没有共同可用的库区</small>
        <small v-else-if="warehouseDirect && invalidDraft?.entry.lines.length && !invalidDraft.entry.zone_id" class="receipt-color-error">{{ sharedPlacement ? '' : invalidColor }} 请选择入库仓库和库区</small>
        <small v-else-if="multi && invalidColor" class="receipt-color-error">{{ invalidColor }} 待修改</small>
        <small v-else-if="warehouseDirect">{{ sharedPlacement ? '本次统一入所选库区' : '确认后按各款色所选库区入库' }}</small>
        <small v-else>提交后由仓库分配库区并确认入库</small>
      </div>
      <ElSelect v-if="multi" v-model="remarkId" class="remark-color" aria-label="备注颜色" :disabled="locked">
        <ElOption v-for="[id, label] in colors" :key="id" :value="id" :label="label" />
      </ElSelect>
      <ElInput v-if="preview || choices?.length" v-model="remark" class="d1-remark" aria-label="入库备注" type="textarea" :rows="2" maxlength="2000" resize="none" placeholder="入库备注（选填）" :disabled="!preview || locked" />
      <div class="footer-actions">
        <ElButton :icon="ArrowLeft" :disabled="saving" @click="router.back()">返回</ElButton>
        <ElButton :icon="Refresh" :disabled="locked || !preview || !!pieceDraft || changed" @click="resetQuantities">重填</ElButton>
        <ElButton type="primary" :loading="saving" :disabled="!!pieceDraft || changed || storageBlocked || !owned.isCurrent() || loading || saving || (!pending && (!preview || !previewReady || !filled.length || !!invalidDraft))" @click="submit">{{ pending ? '核对本次提交' : warehouseDirect ? '确认入库' : '提交待入库' }}</ElButton>
      </div>
    </footer>
  </section>
</template>

<style scoped>
.receipt-color-fields, .receipt-color-zones { display: flex; align-items: center; gap: 8px; max-width: 100%; }
.receipt-color-fields { flex-wrap: wrap; }
.receipt-color-fields :deep(.receipt-set-field) { margin-left: 0; }
.receipt-color-zones { flex-wrap: wrap; gap: 8px 24px; }
.receipt-color-zones strong { max-width: 150px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.remark-color { flex: 0 0 120px; }
.receipt-color-option { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.receipt-color-option > span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.receipt-color-option small { flex: none; font-size: 12px; color: var(--erp-color-text-secondary); }
.footer-bar .receipt-color-error { color: var(--el-color-danger); }
</style>
