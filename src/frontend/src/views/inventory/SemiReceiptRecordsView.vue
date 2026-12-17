<script setup lang="ts">
import ActionSelectButton from '@/components/common/ActionSelectButton.vue'
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue'
import { vGlassSpotlight } from '@/directives/glassSpotlight'
import { computed, ref, watch } from 'vue'
import { AxiosError } from 'axios'
import { ElMessageBox } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { vHorizontalOverflow } from '@/directives/horizontalOverflow'
import { confirmInternalReceiptBatch, confirmInternalReceiptRecord, deleteInternalReceiptRecord, fetchSemiReceiptRecord, fetchSemiReceiptRecords } from '@/api/internalReceipts'
import ReceiptBatchColors from './ReceiptBatchColors.vue'
import DirectSemiReceiptPicker from './DirectSemiReceiptPicker.vue'
import { canOpenPage } from '@/router/pageAccess'
import { onPageReturn } from '@/composables/usePageActive'
import OutboundDocumentLines from './OutboundDocumentLines.vue'
import OutboundSummary from './OutboundSummary.vue'
import { useAuthStore } from '@/stores/auth'
import { materialAttributeFields } from '@/utils/materialAttributes'
import type { SemiReceiptLine, SemiReceiptRecord, ReceiptAttributes } from '@/types/internalReceipt'
import '@/styles/internalReceipt.scss'
const props = defineProps<{ readOnly?: boolean }>()
const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const canConfirm = computed(() => !props.readOnly && (auth.user?.is_superuser === true || auth.hasPermission('inventory.confirm_internalsemifinishedreceipt')))
const outgoing = computed(() => !props.readOnly && (route.name === 'semi-outbound-records' || route.query.direction === 'OUT'))
const canDirect = computed(() => !props.readOnly && !outgoing.value && canOpenPage('direct-semi-receipt', auth))
const directPicker = ref(false)
const direction = computed(() => outgoing.value ? 'OUT' as const : 'IN' as const)
const actionLabel = computed(() => outgoing.value ? '出库' : '入库')
const defaultPageSize = 20
const pageSize = ref(defaultPageSize)
const rows = ref<SemiReceiptRecord[]>([]), total = ref(0), page = ref(1), source = ref(''), search = ref('')
const loading = ref(false), error = ref(''), detailLoading = ref(false), detailError = ref(''), visible = ref(false)
const detail = ref<SemiReceiptRecord | null>(null), dates = ref<string[] | null>([])
const confirming = ref<string | null>(null)
const deleting = ref<string | null>(null)
const warehouseId = ref(''), zoneId = ref('')
const placements = ref<Record<string, { warehouse: string; zone: string }>>({})
const hasBatches = computed(() => rows.value.some(row => row.batch_items?.length))
const hasOutboundDocs = computed(() => outgoing.value && (!rows.value.length || rows.value.some(row => row.outbound)))
const canDeleteMember = computed(() => !props.readOnly && detail.value?.batch_items?.some(item => item.can_delete))
const warehousePlacement = computed(() => !outgoing.value && canConfirm.value
  && detail.value?.status === 'PENDING' && detail.value.source === 'INTERNAL')
const sharedSewingPlacement = computed(() => warehousePlacement.value && detail.value?.plan_category === 'SEWING'
  && Boolean(detail.value.batch_items?.length))
const differentSewingZones = computed(() => sharedSewingPlacement.value
  && new Set(detail.value?.batch_items?.map(item => item.zone_id || '')).size > 1)
const warehouseOptions = computed(() => Array.from(new Map(
  (detail.value?.zones || []).map(zone => [zone.warehouse_id, zone.warehouse]),
)))
const zonesFor = (warehouse: string) => detail.value?.zones?.filter(zone => zone.warehouse_id === warehouse) || []
const zoneOptions = computed(() => zonesFor(warehouseId.value))
const hasSelectedZone = computed(() => {
  const items = detail.value?.batch_items
  if (!items?.length || sharedSewingPlacement.value) {
    return zoneOptions.value.some(zone => zone.id === zoneId.value) && (!items || items.every(item => item.etag))
  }
  return items.every(item => {
    const place = placements.value[item.id]
    return item.etag && place && zonesFor(place.warehouse).some(zone => zone.id === place.zone)
  })
})
function applyPlace(warehouse: string, zone: string) {
  warehouseId.value = warehouse
  zoneId.value = zone
  for (const place of Object.values(placements.value)) Object.assign(place, { warehouse, zone })
}
const number = (value:string) => Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 4 })
const specification = (value:ReceiptAttributes) => value.specification || (value.tube_diameter ? `${value.tube_diameter} × ${value.cutting_length_mm}mm` : '—')
const rowQuantity = (row: SemiReceiptRecord) => row.quantity_totals && row.quantity_totals.length > 1
  ? row.quantity_totals.map(item => `${number(item.quantity)} ${item.unit}`).join('、') : number(row.quantity)
function outboundProducts(row: SemiReceiptRecord) {
  return (row.outbound?.products || []).map(product => ({
    ...product, quantity: product.totals.map(total => `${number(total.quantity)} ${total.unit}`).join('、'),
  }))
}
function outboundDestination(row: SemiReceiptRecord) {
  return row.outbound?.workshop || [...new Set(row.outbound?.lines.map(line => line.counterparty).filter(Boolean))].join('、') || '—'
}
function batchProduct(item: SemiReceiptRecord) {
  return { name: item.product, color: item.product_color || '—', material: item.attributes.material || '—',
    specification: specification(item.attributes), quantity: `${rowQuantity(item)} ${item.unit}`.trim(), voucher: item.receipt_number }
}
const mixedQuantityColumn = computed(() => !outgoing.value && rows.value.some(row => (row.quantity_totals?.length || 0) > 1))
const detailLines = computed<SemiReceiptLine[]>(() => detail.value?.lines?.length ? detail.value.lines : detail.value ? [detail.value] : [])
const multipleDetailLines = computed(() => detailLines.value.length > 1)
const receiptAttributeLabels: Record<string, string> = {
  category: '品类', material: '材质', shape: '截面形状', section_size: '截面尺寸',
  thickness: '厚度', length: '长度', hardness: '硬度', specification: '规格',
  color: '颜色', color_card: '色卡', color_code: '色号', model: '型号/图号', size: '尺寸', process: '工艺版本',
}
function receiptLineAttributes(line: SemiReceiptLine) {
  const attributes = line.attributes
  const snapshot = line.output_material_selection_snapshot?.schema_version === 1
    ? line.output_material_selection_snapshot : attributes.material_selection_snapshot
  const fields = new Map<string, { label: string; value: string }>()
  function add(key: string, value: string | number | null | undefined, label = receiptAttributeLabels[key] || key) {
    const text = String(value ?? '').trim()
    if (text && !fields.has(key)) fields.set(key, { label, value: text })
  }
  const length = String(attributes.cutting_length_mm ?? '').trim()
  const physicalFields = {
    category: attributes.category, material: attributes.material, shape: attributes.tube_shape,
    section_size: attributes.tube_diameter, thickness: attributes.tube_thickness || attributes.thickness,
    length: length && `${length} mm`, hardness: attributes.hardness, specification: attributes.specification,
    color: attributes.color || snapshot?.color_name, color_card: snapshot?.color_card, color_code: snapshot?.color_code,
  }
  for (const [key, value] of Object.entries(physicalFields)) add(key, value, key === 'length' ? '下料长度' : undefined)
  if (snapshot?.schema_version === 1) {
    for (const { key, label, value } of materialAttributeFields({ material_selection_snapshot: snapshot })) {
      if (key !== 'part_name' && key !== 'unit') add(key, value, receiptAttributeLabels[key] || label)
    }
  }
  for (const [key, value] of Object.entries({ ...line.component_material_selection_snapshot?.attributes, ...attributes.component_attributes })) {
    add(`component:${key}`, value, `部位${receiptAttributeLabels[key] || key}`)
  }
  return fields
}
const detailTableRows = computed(() => detailLines.value.map(line => ({
  line, fields: outgoing.value ? null : receiptLineAttributes(line),
})))
const detailAttributeColumns = computed(() => {
  const columns = new Map<string, string>()
  for (const { fields } of detailTableRows.value) {
    fields?.forEach(({ label }, key) => { if (!columns.has(key)) columns.set(key, label) })
  }
  return Array.from(columns, ([key, label]) => ({ key, label }))
})
function detailQuantity(row: SemiReceiptRecord) {
  if (row.quantity_totals && row.quantity_totals.length > 1) return rowQuantity(row)
  if (row.lines && row.lines.length > 1) return `${number(row.quantity)} ${row.unit}`
  return `${number(row.source_detail?.received_quantity || row.quantity)} ${row.source_detail?.output_unit || row.unit}`
}
let sequence = 0, detailSequence = 0
function message(cause:unknown) { return cause instanceof AxiosError ? cause.response?.data?.error?.message || '请求失败，请重试。' : '请求失败，请重试。' }
async function confirm(row: SemiReceiptRecord) {
  if (confirming.value || deleting.value || row.status !== 'PENDING' || !canConfirm.value) return
  if (!hasSelectedZone.value) return
  const fromDetail = visible.value && detail.value?.id === row.id
  if (fromDetail) detailError.value = ''
  confirming.value = row.id
  try {
    if (row.batch_items?.length) {
      await confirmInternalReceiptBatch(row.batch_items.map(item => ({
        id: item.receipt_id || item.id, etag: item.etag!,
        zone_id: sharedSewingPlacement.value ? zoneId.value : placements.value[item.id]!.zone,
      })))
    } else await confirmInternalReceiptRecord(row.receipt_id || row.id, row.etag, zoneId.value)
    if (visible.value && detail.value?.id === row.id) { detailSequence++; visible.value = false; detail.value = null }
    await load()
  } catch (cause) {
    if (visible.value && detail.value?.id === row.id) detailError.value = message(cause)
    else error.value = message(cause)
  }
  finally { confirming.value = null }
}
async function remove(row: SemiReceiptRecord) {
  if (props.readOnly || confirming.value || deleting.value || outgoing.value || row.status !== 'PENDING' || !row.can_delete) return
  const inBatch = detail.value?.batch_items?.some(item => item.id === row.id)
  deleting.value = row.id
  try {
    await ElMessageBox.confirm(`确定删除待入库单“${row.receipt_number}”？本单全部明细将删除，可重新提交入库。`, '删除待入库记录', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
    if (!row.etag) {
      await load()
      error.value = '记录版本缺失，请刷新后重试。'
      return
    }
    await deleteInternalReceiptRecord(row.receipt_id || row.id, row.etag)
    if (detail.value?.id === row.id || inBatch) { detailSequence++; visible.value = false; detail.value = null }
    if (!inBatch && rows.value.length === 1 && page.value > 1) page.value--
    await load()
  } catch (cause) {
    if (cause === 'cancel' || cause === 'close') return
    const failure = message(cause)
    if (cause instanceof AxiosError && [404, 409, 412, 428].includes(cause.response?.status || 0)) {
      if (detail.value?.id === row.id || inBatch) { detailSequence++; visible.value = false; detail.value = null }
      await load()
      error.value = error.value ? `${failure} ${error.value}` : failure
    } else error.value = failure
  } finally { deleting.value = null }
}
async function load(reset=false) {
  if (reset) page.value=1
  const current=++sequence
  loading.value=true; error.value=''
  try {
    const result=await fetchSemiReceiptRecords({direction:direction.value,page:page.value,page_size:pageSize.value,source:props.readOnly?'INTERNAL':source.value,search:search.value.trim(),date_from:dates.value?.[0],date_to:dates.value?.[1],product_line_id:route.query.product_line_id || undefined})
    if (current!==sequence) return
    if (!outgoing.value && page.value > 1 && !result.items.length) {
      await load(true)
      return
    }
    rows.value=result.items; total.value=result.total
  } catch (cause) { if (current===sequence) { error.value=message(cause); rows.value=[] } }
  finally { if (current===sequence) loading.value=false }
}
async function open(row:SemiReceiptRecord) {
  const current=++detailSequence
  visible.value=true; detailLoading.value=true; detail.value=null; detailError.value=''
  warehouseId.value = ''; zoneId.value = ''
  placements.value = {}
  try {
    const result = await fetchSemiReceiptRecord(row.id, direction.value)
    if (current !== detailSequence) return
    detail.value = result
    if (sharedSewingPlacement.value && result.batch_items?.length) {
      // 合单表头沿用首张单的库区，只能预选所有原单一致的仓和库区。
      const saved = result.batch_items.map(item => result.zones?.find(zone => zone.id === item.zone_id))
      const first = saved[0]
      if (first && saved.every(zone => zone?.warehouse_id === first.warehouse_id)) {
        warehouseId.value = first.warehouse_id
        if (!differentSewingZones.value) zoneId.value = first.id
      }
      return
    }
    const savedZone = result.zones?.find(zone => zone.id === result.zone_id)
    const cuttingZone = result.status === 'PENDING' && result.plan_category === 'CUTTING' ? result.zones?.[0] : undefined
    const initialZone = savedZone ?? cuttingZone
    if (initialZone) {
      warehouseId.value = initialZone.warehouse_id
      if (savedZone || result.zones?.length === 1) zoneId.value = initialZone.id
    }
    for (const item of result.batch_items || []) {
      const saved = result.zones?.find(zone => zone.id === item.zone_id)
      placements.value[item.id] = { warehouse: saved?.warehouse_id || warehouseId.value, zone: saved?.id || zoneId.value }
    }
  }
  catch(cause) { if(current===detailSequence) detailError.value=message(cause) }
  finally { if(current===detailSequence) detailLoading.value=false }
}
watch(() => [direction.value, route.query.product_line_id], () => { visible.value=false; detail.value=null; source.value=''; void load(true) }, { immediate: true })
onPageReturn(() => { if (canDirect.value && !visible.value) void load() })
</script>

<template>
  <section class="internal-receipt-page erp-glass-list">
    <section v-glass-spotlight class="erp-list-filter">
    <header class="receipt-heading erp-list-heading">
      <h1>{{ readOnly ? '半成品入库记录' : outgoing ? '半成品出库记录' : '车间入库' }}</h1>
      <span v-if="outgoing" class="muted">共 {{ total }} 条出库记录</span>
      <ElButton v-if="outgoing" class="erp-button-motion" @click="router.push({name:'material-inventory'})">材料汇总</ElButton>
      <ElButton v-if="canDirect" type="primary" class="erp-button-motion" @click="directPicker = true">直接入库</ElButton>
    </header>
    <div class="receipt-filters erp-list-filters">
      <ElInput v-model="search" clearable :placeholder="outgoing ? '出库单号、任务单号、产品或部位' : '搜索入库单号、生产订单、产品或部位'"
        @keyup.enter="load(true)" @clear="load(true)" />
      <ElSelect v-if="!readOnly" v-model="source" placeholder="全部来源" :aria-label="`${actionLabel}来源`" @change="load(true)">
        <ElOption label="全部来源" value="" />
        <ElOption :label="outgoing ? '生产领用出库' : '厂内入库'" value="INTERNAL" />
        <ElOption :label="outgoing ? '其他出库' : '外发入库'" value="EXTERNAL" />
      </ElSelect>
      <ElDatePicker v-model="dates" type="daterange" value-format="YYYY-MM-DD" :start-placeholder="`${actionLabel}开始日期`"
        :end-placeholder="`${actionLabel}结束日期`" @change="load(true)" />
      <ElButton class="erp-button-motion" @click="load()">刷新</ElButton>
      <div class="erp-list-filter-actions">
        <ElButton class="erp-button-motion" @click="search=''; source=''; dates=[]; load(true)">重置</ElButton>
        <ElButton class="erp-button-motion" type="primary" :loading="loading" @click="load(true)">应用筛选</ElButton>
      </div>
    </div>
    </section>
    <DirectSemiReceiptPicker v-if="directPicker && canDirect" v-model="directPicker" />
    <section class="erp-list-data">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
      <div class="erp-list-table-frame">
        <div v-horizontal-overflow class="receipt-records-table receipt-table-scroll erp-list-table-scroll scroll-actions-container" v-loading="loading">
          <table class="receipt-table erp-list-native-table erp-list-native-table--nowrap">
            <colgroup v-if="hasOutboundDocs">
              <col style="width:144px"><col style="width:156px"><col style="width:136px"><col style="width:156px">
              <col style="width:122px"><col style="width:150px"><col style="width:180px">
              <col style="width:192px"><col style="width:116px"><col style="width:90px"><col style="width:84px">
            </colgroup>
            <colgroup v-else>
              <col style="width:144px"><col style="width:178px"><col style="width:96px"><col style="width:128px">
              <col v-if="outgoing" style="width:96px"><col style="width:80px"><col style="width:80px"><col style="width:128px">
              <col :style="{ width: hasBatches ? '148px' : '86px' }"><col v-if="outgoing" style="width:76px"><col style="width:100px"><col :style="{ width: mixedQuantityColumn ? '132px' : '82px' }">
              <col style="width:58px"><col v-if="!outgoing" style="width:96px"><col style="width:106px"><col style="width:82px">
              <col :style="{ width: outgoing ? '190px' : '80px' }">
            </colgroup>
            <thead>
              <tr v-if="hasOutboundDocs">
                <th>生产任务单号</th><th>出库单号</th><th>出库来源</th><th>领料车间 / 加工厂</th>
                <th>产品</th><th>产品颜色</th><th>部位 / 裁片</th><th class="number">本次出库</th>
                <th>出库日期</th><th>状态</th><th class="scroll-actions-cell">操作</th>
              </tr>
              <tr v-else>
                <th>生产任务单号</th><th>{{ actionLabel }}单号</th><th>{{ actionLabel }}来源</th><th>产品</th>
                <th v-if="outgoing">部位</th><th>品类</th><th>材质</th><th>规格</th><th>颜色</th><th v-if="outgoing">厚度</th>
                <th>加工阶段</th><th class="number">数量</th><th>单位</th><th v-if="!outgoing">提交人</th>
                <th>{{ actionLabel }}日期</th><th>状态</th><th class="scroll-actions-cell">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in rows" :key="row.id" :data-task-number="row.production_order" :data-status="row.status">
                <td :title="row.production_order"><strong>{{ row.production_order || '—' }}</strong></td>
                <td :title="row.batch_items?.map(item => item.receipt_number).join('、') || row.receipt_number">{{ row.receipt_number }}</td>
                <td><span class="erp-list-tag" :class="row.source==='EXTERNAL' ? 'erp-list-tag--info' : 'erp-list-tag--brand'">{{ row.source_display }}</span></td>
                <td v-if="hasOutboundDocs" :title="outboundDestination(row)">{{ outboundDestination(row) }}</td>
                <td :title="row.product">{{ row.product }}</td>
                <template v-if="hasOutboundDocs">
                  <td>
                    <ReceiptBatchColors v-if="row.outbound?.products?.length" :products="outboundProducts(row)" quantity-label="本次出库" />
                    <template v-else>{{ row.product_color || '—' }}</template>
                  </td>
                  <td>
                    <OutboundSummary v-if="row.outbound" :lines="row.outbound.lines" />
                    <ProcessingMaterialDetails v-else :materials="row">{{ row.attributes.part_name }}</ProcessingMaterialDetails>
                  </td>
                  <td class="number" :title="detailQuantity(row)">{{ detailQuantity(row) }}</td>
                </template>
                <template v-else>
                  <td v-if="outgoing" :title="row.attributes.part_name" class="primary-text"><ProcessingMaterialDetails :materials="row">{{ row.attributes.part_name }}</ProcessingMaterialDetails></td>
                  <td>{{ row.attributes.category }}</td><td>{{ row.attributes.material }}</td>
                  <td :title="specification(row.attributes)">{{ specification(row.attributes) }}</td>
                  <td v-if="row.batch_items?.length"><ReceiptBatchColors :products="row.batch_items.map(batchProduct)" /></td>
                  <td v-else :title="row.attributes.color">{{ row.attributes.color }}</td>
                  <td v-if="outgoing">{{ row.attributes.tube_thickness || row.attributes.thickness || '—' }}</td>
                  <td>{{ row.stage }}</td>
                  <td class="number" :class="{ 'receipt-mixed-quantity': mixedQuantityColumn && (row.quantity_totals?.length || 0) > 1 }" :title="rowQuantity(row)">{{ rowQuantity(row) }}</td>
                  <td>{{ row.unit }}</td>
                  <td v-if="!outgoing" :title="row.submitted_by">{{ row.submitted_by || '—' }}</td>
                </template>
                <td>{{ row.receipt_date }}</td>
                <td><span class="erp-list-tag" :class="row.status === 'PENDING' ? 'erp-list-tag--warning' : 'erp-list-tag--success'">{{ row.status === 'PENDING' ? '待入库' : `已${actionLabel}` }}</span></td>
                <td class="scroll-actions-cell">
                  <ActionSelectButton v-if="hasOutboundDocs" @click="open(row)" />
                  <template v-else-if="outgoing">
                    <button class="receipt-link" @click="open(row)">查看</button>
                    <button v-if="row.status === 'PENDING' && canConfirm" class="receipt-link receipt-confirm-link" :disabled="Boolean(confirming || deleting)" data-testid="confirm-semi-receipt" @click="confirm(row)">{{ confirming === row.id ? '确认中…' : '确认入库' }}</button>
                  </template>
                  <ElDropdown v-else trigger="click" placement="bottom-end" :persistent="false">
                    <ActionSelectButton :loading="confirming === row.id || deleting === row.id" />
                    <template #dropdown>
                      <ElDropdownMenu>
                        <ElDropdownItem data-testid="view-semi-receipt" @click="open(row)">查看</ElDropdownItem>
                        <ElDropdownItem v-if="row.status === 'PENDING' && canConfirm" :disabled="Boolean(confirming || deleting)" data-testid="confirm-semi-receipt" @click="open(row)">确认入库</ElDropdownItem>
                        <ElDropdownItem v-if="!readOnly && row.status === 'PENDING' && row.can_delete" :disabled="Boolean(confirming || deleting)" data-testid="delete-semi-receipt" divided @click="remove(row)">删除</ElDropdownItem>
                      </ElDropdownMenu>
                    </template>
                  </ElDropdown>
                </td>
              </tr>
              <tr v-if="!rows.length && !loading"><td :colspan="hasOutboundDocs ? 11 : 15" class="empty">{{ error ? '加载失败，请重试' : `暂无${actionLabel}记录` }}</td></tr>
            </tbody>
          </table>
        </div>
      </div>
      <footer v-if="outgoing" class="receipt-pagination erp-list-footer"><span class="muted">按领料单和实际发出批次展示</span><ElPagination v-model:current-page="page" :page-size="pageSize" :total="total" layout="total, prev, pager, next" @current-change="load()" /></footer>
      <footer v-else-if="!error && total > defaultPageSize" class="erp-list-footer">
        <span>共 {{ total }} 条</span>
        <ElPagination v-model:current-page="page" v-model:page-size="pageSize" :total="total"
          :page-sizes="[defaultPageSize, 50, 100]" :disabled="loading" layout="sizes, prev, pager, next"
          @current-change="load()" @size-change="load(true)" />
      </footer>
    </section>
    <AppWindowDialog v-model="visible" :title="detail ? `${detail.source_display} · 来源详情` : `${actionLabel}来源详情`" :width="outgoing && !hasOutboundDocs ? 1180 : '80vw'" :height="660" :min-width="760" :min-height="440" class="semi-receipt-source-dialog" :close-on-click-modal="false">
      <div v-loading="detailLoading" class="receipt-detail-body"><ElAlert v-if="detailError" :title="detailError" type="error" :closable="false"/><template v-if="detail">
        <div class="receipt-detail-title"><h2>{{ detail.production_order || '—' }}</h2><span class="receipt-tag" :class="{external:detail.source==='EXTERNAL'}">{{ detail.source_display }}</span><span class="receipt-tag" :class="detail.status === 'PENDING' ? 'warning' : 'success'">{{ detail.status === 'PENDING' ? '待入库' : `已${actionLabel}` }}</span></div>
        <div class="receipt-detail-grid" :class="{ 'workshop-receipt-info': detail.outbound || (!outgoing && detail.source === 'INTERNAL') }">
          <label v-if="detail.batch_items?.length">本次入库<strong>{{ detail.batch_items.length }} 款色 · {{ detailQuantity(detail) }}</strong></label>
          <label v-else>{{ actionLabel }}单号<strong>{{ detail.receipt_number }}</strong></label>
          <label>产品<strong>{{ detail.product }}</strong></label>
          <label v-if="detail.outbound?.workshop">领料车间<strong>{{ detail.outbound.workshop }}</strong></label>
          <label v-if="detail.outbound?.order_number">外发总单<strong>{{ detail.outbound.order_number }}</strong></label>
          <label v-if="!outgoing">{{ detail.source==='INTERNAL' ? '厂内工序' : '加工厂' }}<strong>{{ detail.source_detail?.workshop || detail.source_detail?.factory || '—' }}</strong></label>
          <label v-if="!outgoing && detail.source === 'EXTERNAL'">{{ detail.source_detail?.is_plan ? '委外总单' : '原外发单' }}<strong>{{ detail.source_detail?.source_number || '—' }}</strong></label>
          <label>{{ actionLabel }}日期<strong>{{ detail.receipt_date }}</strong></label>
          <label v-if="detail.outbound">本次出库<strong>{{ detailQuantity(detail) }}</strong></label>
          <label v-else-if="!warehousePlacement && !detail.batch_items?.length">材料仓 / 库区<strong>{{ detail.status === 'PENDING' && !detail.zone ? '待仓库分配' : `${detail.warehouse} / ${detail.zone}` }}</strong></label>
          <label>{{ actionLabel }}人<strong>{{ detail.actor }}</strong></label>
          <div v-if="warehousePlacement" class="receipt-placement">
            <label>{{ detail.batch_items?.length ? '统一设置半成品仓' : '半成品仓' }}
              <ElSelect v-model="warehouseId" aria-label="半成品仓" :disabled="!!confirming || !warehouseOptions.length"
                :placeholder="warehouseOptions.length ? '请选择半成品仓' : '暂无可用半成品仓'" @change="applyPlace($event, '')">
                <ElOption v-for="[id, name] in warehouseOptions" :key="id" :label="name" :value="id" />
              </ElSelect>
            </label>
            <label>库区
              <ElSelect v-model="zoneId" aria-label="库区" :disabled="!!confirming || !warehouseId" :placeholder="differentSewingZones ? '原库区不同，请统一选择' : '请选择库区'" @change="applyPlace(warehouseId, $event)">
                <ElOption v-for="zone in zoneOptions" :key="zone.id" :label="zone.name" :value="zone.id" />
              </ElSelect>
            </label>
          </div>
        </div>
        <template v-if="detail.batch_items?.length">
          <h3>{{ warehousePlacement ? '分款入库' : '分款明细' }}</h3>
          <div class="receipt-table-scroll">
            <table class="receipt-table receipt-batch-table">
              <thead><tr>
                <th>入库单号</th><th>产品</th><th>产品颜色</th><th class="number">本次入库</th>
                <template v-if="(warehousePlacement && !sharedSewingPlacement) || detail.status !== 'PENDING'"><th>半成品仓</th><th>库区</th></template>
                <th>备注</th><th v-if="canDeleteMember" class="member-operation">操作</th>
              </tr></thead>
              <tbody><tr v-for="item in detail.batch_items" :key="item.id">
                <td>{{ item.receipt_number }}</td><td :title="item.product">{{ item.product }}</td>
                <td :title="item.product_color">{{ item.product_color || '—' }}</td>
                <td class="number" :title="batchProduct(item).quantity">{{ batchProduct(item).quantity }}</td>
                <template v-if="warehousePlacement && !sharedSewingPlacement">
                  <td><ElSelect v-model="placements[item.id]!.warehouse" :aria-label="item.product_color + '半成品仓'"
                    :disabled="!!confirming || !warehouseOptions.length" placeholder="选择半成品仓" @change="placements[item.id]!.zone = ''">
                    <ElOption v-for="[id, name] in warehouseOptions" :key="id" :label="name" :value="id" />
                  </ElSelect></td>
                  <td><ElSelect v-model="placements[item.id]!.zone" :aria-label="item.product_color + '库区'"
                    :disabled="!!confirming || !placements[item.id]!.warehouse" placeholder="选择库区">
                    <ElOption v-for="zone in zonesFor(placements[item.id]!.warehouse)" :key="zone.id" :value="zone.id" :label="zone.name" />
                  </ElSelect></td>
                </template>
                <template v-else-if="detail.status !== 'PENDING'">
                  <td :title="item.warehouse">{{ item.warehouse || '—' }}</td><td :title="item.zone">{{ item.zone || '—' }}</td>
                </template>
                <td :title="item.remark">{{ item.remark || '—' }}</td>
                <td v-if="canDeleteMember"><ElButton v-if="item.can_delete" link type="danger" :disabled="!!confirming || !!deleting" @click="remove(item)">删除</ElButton></td>
              </tr></tbody>
            </table>
          </div>
        </template>
        <template v-if="detail.source === 'EXTERNAL' && detail.source_detail?.source_type === 'TUBE_OUTSOURCING_RETURN'">
          <h3>{{ detail.source_detail.is_plan ? '委外总单入库' : '外发回货' }}</h3>
          <div class="receipt-detail-grid receipt-detail-progress">
            <label v-if="!detail.source_detail.is_plan">材料来源<strong>{{ detail.source_detail.source_kind_label || '—' }}</strong></label>
            <label>{{ detail.source_detail.is_plan ? '入库单号' : '回货单号' }}<strong>{{ detail.source_detail.receipt_number || detail.receipt_number }}</strong></label>
            <label>{{ detail.source_detail.is_plan ? '本次实收' : '实收数量' }}<strong>{{ detailQuantity(detail) }}</strong></label>
            <template v-if="!detail.source_detail.is_plan && !multipleDetailLines">
              <label>原料颜色<strong>{{ detail.source_detail.raw_color || '—' }}</strong></label>
              <label>喷塑颜色<strong>{{ detail.source_detail.spray_color || detail.attributes.color || '—' }}</strong></label>
              <label>实发数量<strong>{{ number(detail.source_detail.dispatched_quantity || '0') }} {{ detail.source_detail.output_unit || detail.unit }}</strong></label>
              <label>少回数量<strong>{{ number(detail.source_detail.shortage_quantity || '0') }} {{ detail.source_detail.output_unit || detail.unit }}</strong></label>
              <label>少回原因<strong>{{ detail.source_detail.shortage_reason || '—' }}</strong></label>
            </template>
          </div>
        </template>
        <OutboundDocumentLines v-if="detail.outbound" :document="detail.outbound" />
        <h3 v-else>{{ actionLabel }}明细</h3>
        <div v-if="!detail.outbound" class="receipt-table-scroll">
          <table class="receipt-table" :style="outgoing ? undefined : { minWidth: `${(detail.batch_items?.length ? 600 : 360) + detailAttributeColumns.length * 108}px` }">
            <thead><tr>
              <template v-if="detail.batch_items?.length"><th>产品</th><th>产品颜色</th></template>
              <th>{{ detail.batch_items?.length && detail.plan_category === 'CUTTING' ? '裁片' : '部位' }}</th>
              <template v-if="outgoing"><th>品类</th><th>材质</th><th>规格</th><th>颜色</th><th>厚度</th></template>
              <template v-else><th v-for="column in detailAttributeColumns" :key="column.key" class="receipt-attribute-cell">{{ column.label }}</th></template>
              <th>加工阶段</th><th class="number">数量</th><th>单位</th>
            </tr></thead>
            <tbody><tr v-for="{ line, fields } in detailTableRows" :key="line.id">
              <template v-if="detail.batch_items?.length"><td :title="line.product">{{ line.product }}</td><td>{{ line.product_color || '—' }}</td></template>
              <td><ProcessingMaterialDetails :materials="line">{{ line.attributes.part_name }}</ProcessingMaterialDetails></td>
              <template v-if="outgoing">
                <td>{{ line.attributes.category }}</td><td>{{ line.attributes.material }}</td><td>{{ specification(line.attributes) }}</td>
                <td>{{ line.attributes.color }}</td><td>{{ line.attributes.tube_thickness || line.attributes.thickness || '—' }}</td>
              </template>
              <template v-else>
                <td v-for="column in detailAttributeColumns" :key="column.key" class="receipt-attribute-cell">{{ fields?.get(column.key)?.value || '—' }}</td>
              </template>
              <td>{{ line.stage }}</td><td class="number">{{ number(line.quantity) }}</td><td>{{ line.unit }}</td>
            </tr></tbody>
          </table>
        </div>
        <template v-if="multipleDetailLines && detailLines.some(line => line.return_detail)">
          <h3>部位回货差额</h3>
          <div class="receipt-table-scroll"><table class="receipt-table">
            <thead><tr><th>部位</th><th>原料颜色</th><th>喷塑颜色</th><th>实发数量</th><th>少回数量</th><th>少回原因</th></tr></thead>
            <tbody><tr v-for="line in detailLines" :key="line.id"><td>{{ line.attributes.part_name }}</td>
              <td>{{ line.return_detail?.raw_color || '—' }}</td>
              <td>{{ line.return_detail?.spray_color || line.attributes.color || '—' }}</td>
              <td>{{ line.return_detail?.dispatched_quantity == null ? '—' : `${number(line.return_detail.dispatched_quantity)} ${line.unit}` }}</td>
              <td>{{ line.return_detail?.shortage_quantity == null ? '—' : `${number(line.return_detail.shortage_quantity)} ${line.unit}` }}</td>
              <td>{{ line.return_detail?.shortage_reason || '—' }}</td>
            </tr></tbody>
          </table></div>
        </template>
        <div v-if="outgoing && detail.source_detail?.before_quantity != null" class="receipt-detail-grid"><label>出库前库存<strong>{{ detail.source_detail.before_quantity }}</strong></label><label>出库后库存<strong>{{ detail.source_detail.after_quantity }}</strong></label></div><p v-if="!detail.batch_items?.length" class="receipt-detail-remark">备注：{{ detail.source_detail?.remark || detail.remark || '—' }}</p>
      </template></div>
      <template #footer>
        <ElButton @click="visible=false">关闭</ElButton>
        <ElButton v-if="!outgoing && canConfirm && detail?.status === 'PENDING'" type="primary"
          data-testid="confirm-receipt-in-detail" :loading="confirming === detail.id"
          :disabled="!detail.etag || Boolean(confirming || deleting) || (warehousePlacement && !hasSelectedZone)" @click="confirm(detail)">确认入库</ElButton>
      </template>
    </AppWindowDialog>
  </section>
</template>

<style scoped lang="scss">
.receipt-heading > .el-button { margin-left: auto; }
.receipt-filters > :deep(.el-input) { width: min(100%, 320px); }
.receipt-filters > :deep(.el-select) { width: 140px; }
.receipt-filters > :deep(.el-date-editor) { width: 270px; flex: none; }
.receipt-records-table .receipt-table { min-width: 1500px; }
.receipt-batch-table { min-width: 1020px; }
.receipt-batch-table th:first-child { width: 170px; }
.receipt-batch-table .member-operation { width: 72px; }
.receipt-batch-table td:has(.el-select) { padding-inline: 6px; }
.receipt-table .receipt-attribute-cell { white-space: normal; overflow-wrap: anywhere; }
.receipt-records-table td.receipt-mixed-quantity { white-space: normal; overflow-wrap: anywhere; padding-block: 4px; }
.receipt-link { border: 0; padding: 0; background: none; color: var(--erp-color-brand); cursor: pointer; font: inherit; }
.receipt-confirm-link { margin-left: 10px; color: var(--erp-color-success); }
.receipt-link:disabled { cursor: not-allowed; opacity: .6; }
</style>
