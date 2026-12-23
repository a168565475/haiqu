<script setup lang="ts">
import { receiptQualitySuffix } from '@/utils/unifiedOutsourcingDisplay'
import { computed, ref, watch } from 'vue'
import { groupPowderLines } from '@/utils/powderGroups'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import SewingProductSelect from './SewingProductSelect.vue'
import { fetchTubeOrder } from '@/api/tubeOutsourcing'
import type { SewingGroupCorrection, SewingGroupRecord } from '@/types/sewingPlanOperations'
import type { TubeOrderDetail } from '@/types/tubeOutsourcing'
import { compactDecimal } from '@/utils/compactDecimal'
import { formatOutsourcingMoney } from '@/utils/outsourcingPrices'
import { isCuttingSource, sewingMemberLabel, tubeMaterialColumn, tubeSourceLabels, wholeTubeQuantity } from '@/utils/tubeOutsourcing'
import { createClientUuid } from '@/utils/clientUuid'

const props = defineProps<{ record: SewingGroupRecord; members: TubeOrderDetail[]; order: TubeOrderDetail; warehouse: boolean; warehouseView: boolean; busy: boolean; issue: string }>()
const emit = defineEmits<{ close: []; correct: [payload: SewingGroupCorrection] }>()
const editing = ref<'' | 'UPDATE' | 'DELETE'>('')
const date = ref(props.record.business_date)
const values = ref<Record<string,string>>({})
const issue = ref('')
const dispatch = computed(() => props.record.record_kind === 'DISPATCH')
const tube = computed(() => props.order.category ? props.order.category === 'tube' : !isCuttingSource(props.order.source_kind))
const tubePrices = computed(() => tube.value && dispatch.value && !props.warehouseView)
const selectedProduct = ref(props.record.products[0]?.plan_id || '')
const batches = ref(new Map<string, TubeOrderDetail>())
const batchErrors = ref(new Map<string, string>())
const retry = ref(0)
watch([selectedProduct, () => props.record, () => props.warehouseView, retry], async (_, __, onCleanup) => {
  let current = true
  onCleanup(() => { current = false })
  batches.value.clear()
  batchErrors.value.clear()
  if (!tube.value || !dispatch.value) return
  const links = props.record.products.filter(link => link.plan_id === selectedProduct.value)
  await Promise.all(links.map(async link => {
    try {
      const batch = await fetchTubeOrder(link.record_id, props.warehouseView)
      if (!current) return
      if (batch.id !== link.record_id || batch.is_plan || batch.plan_id !== link.plan_id) throw new Error('外发批次与当前产品不符。')
      batches.value.set(link.record_id, batch)
    } catch (error) {
      if (current) batchErrors.value.set(link.record_id, error instanceof Error ? error.message : '读取失败')
    }
  }))
}, { immediate: true })
const records = computed(() => props.record.products.map(link => {
  const member = props.members.find(m => m.id === link.plan_id)
  const product = props.order.sewing_products?.find(m => m.id === link.plan_id)
  const label = product ? sewingMemberLabel(product) : '—'
  const sent = dispatch.value ? member?.dispatch_records?.find(r => r.id === link.record_id) : undefined
  const received = !dispatch.value ? member?.receipt_records?.find(r => r.id === link.record_id) : undefined
  const batch = batches.value.get(link.record_id)
  const lines = sent ? sent.lines.map(line => ({
    id: line.component_identity, name: line.part_name || '—', unit: line.unit || (tube.value ? '支' : ''), quantity: line.quantity,
    attributes: batch?.lines.find(item => item.component_identity === line.component_identity)
      || member?.lines.find(item => item.component_identity === line.component_identity),
    factory: line.factory_name, source: (tube.value ? [tubeSourceLabels[sent.source_kind], batch?.warehouse_name, sent.zone_name]
      : [line.processor_source?.factory_name, line.processor_source?.order_number, sent.zone_name]).filter(Boolean).join(' / '),
  })) : (received?.lines || []).map(line => {
    const saved = member?.lines.find(item => item.id === line.order_line_id)
    return { id: line.component_identity, name: line.part_name || '—', unit: line.unit || (tube.value ? '支' : ''), quantity: line.received_quantity,
      attributes: { ...saved, ...line }, factory: saved?.factory_name || '—', source: [received?.warehouse_name, line.zone_name].filter(Boolean).join(' / ') }
  })
  return { id: link.record_id, planId: link.plan_id,
    label, number: sent?.order_number || received?.receipt_number, qualityStatus: received?.quality_status, lines }
}))
const powderTotals = computed(() => !tube.value ? [] : groupPowderLines(records.value.flatMap<(typeof records.value)[number]['lines'][number]>(r => r.lines),
  row => row.attributes || {}, row => row.source).map(lines => ({ ...lines[0]!, total: lines.reduce((n,l) => n + Number(l.quantity), 0) })))
const products = computed(() => [...new Map(records.value.map(r => [r.planId, { id: r.planId, label: r.label }])).values()])
const recordTables = computed(() => {
  if (props.order.screen_print_pieces) return records.value.length ? [records.value] : []
  return records.value.filter(record => record.planId === selectedProduct.value).map(record => [record])
})
const editable = computed(() => props.warehouse && props.record.can_correct && records.value.every(r => r.number && r.lines.length)
  && props.record.products.every(link => {
    const permission = props.members.find(m => m.id === link.plan_id)?.permissions
    return dispatch.value ? permission?.can_correct_dispatch : permission?.can_correct_receive
  }))
function edit(kind: 'UPDATE' | 'DELETE') {
  issue.value = ''; editing.value = kind
  date.value = props.record.business_date
  values.value = Object.fromEntries(records.value.flatMap(r => r.lines.map(l => [r.id + ':' + l.id,compactDecimal(l.quantity)])))
}
function confirm() {
  if (!editable.value || !editing.value || props.busy) return
  const common = { client_request_id: createClientUuid(), record_kind: props.record.record_kind, record_id: props.record.id }
  if (editing.value === 'DELETE') { emit('correct', { ...common, operation:'DELETE' }); return }
  if (!date.value) { issue.value = '请选择实际业务日期。'; return }
  const productUpdates = records.value.map(r => ({ record_id:r.id, lines:r.lines.map(l => ({component_identity:l.id, quantity:values.value[r.id + ':' + l.id]?.trim() || ''})) }))
  const invalid = productUpdates.find(r => r.lines.some(l => (wholeTubeQuantity(l.quantity) || 0) < 1))
  if (invalid) {
    selectedProduct.value = records.value.find(r => r.id === invalid.record_id)!.planId
    issue.value = '每个原凭证明细都须保留正整数数量。'
    return
  }
  emit('correct', { ...common, operation:'UPDATE', business_date:date.value, products: productUpdates })
}
</script>
<template>
  <AppWindowDialog :model-value="true" :title="dispatch ? '材料发出凭证' : order.sewing_inputs ? '部位入库凭证' : '外发入库凭证'" :width="1800" class="tube-outsourcing-detail-dialog plan-record-dialog" :show-close="!busy" :close-on-click-modal="!busy" :close-on-press-escape="!busy" @update:model-value="value => !value && !busy && emit('close')">
    <p>{{ order.task_number }} · {{ record.record_number }} · {{ record.business_date }} · {{ record.remark }}</p>
    <ElAlert v-if="issue || props.issue" :title="issue || props.issue" type="warning" :closable="false" />
    <ElAlert v-if="editing === 'DELETE'" type="warning" title="作废后将撤销本次凭证，并恢复相应数量和库存。" :closable="false" />
    <label v-if="editing === 'UPDATE'" class="form-field"><span>业务日期</span><ElDatePicker v-model="date" type="date" value-format="YYYY-MM-DD" aria-label="调整业务日期" :disabled="busy" /></label>
    <div v-if="tube && !editing && powderTotals.length" class="tube-detail-table-wrap"><table class="tube-detail-table"><thead><tr><th>管件</th><th>规格 / 壁厚 / 下料长</th><th>喷塑颜色</th><th>加工厂</th><th>来源 / 库区</th><th>合计支数</th></tr></thead><tbody><tr v-for="(r,i) in powderTotals" :key="i"><td>{{ r.name }}</td><td>{{ r.attributes?.powder_specification || r.attributes?.specification }} / {{ r.attributes?.thickness }} / {{ r.attributes?.cutting_length_mm }} mm</td><td>{{ r.attributes?.spray_color }}</td><td>{{ r.factory }}</td><td>{{ r.source }}</td><td>{{ r.total }}</td></tr></tbody></table></div>
    <SewingProductSelect v-if="!order.screen_print_pieces" v-model="selectedProduct" :products="products" label="凭证产品颜色" :disabled="busy" />
    <section v-for="table in recordTables" :key="table[0]!.id" :aria-label="order.screen_print_pieces ? '各色裁片明细' : table[0]!.label">
      <h3 v-if="!order.screen_print_pieces">{{ table[0]!.number || '原凭证资料不可用' }}{{ receiptQualitySuffix(table[0]!.qualityStatus) }}</h3>
      <template v-if="tube && dispatch && !batches.has(table[0]!.id)">
        <p v-if="batchErrors.has(table[0]!.id)" role="alert">管件明细读取失败：{{ batchErrors.get(table[0]!.id) }} <ElButton link @click="retry++">重新读取</ElButton></p>
        <p v-else role="status">正在读取原批次管件明细…</p>
      </template>
      <div class="tube-detail-table-wrap"><table class="tube-detail-table">
        <thead><tr>
          <template v-if="order.screen_print_pieces"><th>产品及颜色</th><th>凭证号</th></template>
          <th>{{ order.screen_print_pieces ? '裁片' : tube ? '管件' : dispatch ? '裁片 / 部位' : '回货部位' }}</th>
          <template v-if="tube"><th>材质</th><th>规格</th><th>形状</th><th>厚度 mm</th><th>喷塑颜色</th><th>切割长度 mm</th></template>
          <th>加工厂</th><th>{{ dispatch ? '来源 / 库区' : '入库库区' }}</th><th class="num record-quantity">数量</th>
          <template v-if="tubePrices"><th>单支喷塑面积（㎡）</th><th>本批喷塑面积（㎡）</th><th>计价方式</th><th>单价</th><th>金额</th></template>
        </tr></thead>
        <tbody v-for="r in table" :key="r.id">
          <tr v-if="order.screen_print_pieces && !r.lines.length"><td>{{ r.label }}</td><td colspan="5">原凭证资料不可用</td></tr>
          <tr v-for="l in r.lines" :key="l.id">
            <template v-if="order.screen_print_pieces"><td>{{ r.label }}</td><td>{{ r.number || '—' }}{{ receiptQualitySuffix(r.qualityStatus) }}</td></template>
            <td>{{ l.name }}</td>
            <template v-if="tube"><td>{{ l.attributes?.material || '—' }}</td><td>{{ l.attributes?.specification || '—' }}</td>
              <td>{{ tubeMaterialColumn(l.attributes || {}, 'shape') }}</td><td>{{ tubeMaterialColumn(l.attributes || {}, 'thickness') }}</td>
              <td>{{ tubeMaterialColumn(l.attributes || {}, 'spray_color') }}</td><td>{{ compactDecimal(l.attributes?.cutting_length_mm) }}</td></template>
            <td>{{ l.factory }}</td><td>{{ l.source || '—' }}</td>
            <td class="num">
              <ElInput v-if="editing === 'UPDATE'" v-model="values[r.id + ':' + l.id]" class="record-quantity-input" :disabled="busy" :aria-label="r.label + ' ' + l.name + '更正数量'">
                <template #suffix>{{ l.unit }}</template>
              </ElInput>
              <template v-else>{{ compactDecimal(l.quantity) }} {{ l.unit }}</template>
            </td>
            <template v-if="tubePrices"><td>{{ compactDecimal(l.attributes?.unit_area_sqm) }}</td><td>{{ compactDecimal(l.attributes?.line_area_sqm) }}</td>
              <td>{{ l.attributes?.price_unit === 'SQUARE_METER' ? '按㎡' : l.attributes?.price_unit === 'PIECE' ? '按支' : '—' }}</td>
              <td>{{ l.attributes ? formatOutsourcingMoney(l.attributes.unit_price) + (l.attributes.price_unit === 'SQUARE_METER' ? ' 元/㎡' : ' 元/支') : '—' }}</td>
              <td>{{ formatOutsourcingMoney(l.attributes?.planned_amount, '—') }}</td></template>
          </tr>
        </tbody>
      </table></div>
    </section>
    <section v-if="record.materials.length"><h3>整单共用辅料</h3><div class="tube-detail-table-wrap"><table class="tube-detail-table"><thead><tr><th>辅料</th><th>加工厂</th><th>库区</th><th>实发</th></tr></thead><tbody><tr v-for="m in record.materials" :key="m.id">
      <td>{{ m.name }}</td><td>{{ m.factory_name }}</td><td>{{ m.zone_name }}</td><td>{{ compactDecimal(m.quantity) }} {{ m.unit }}</td>
    </tr></tbody></table></div></section>
    <template #footer><ElButton :disabled="busy" @click="emit('close')">关闭</ElButton>
      <template v-if="editable"><template v-if="!editing"><ElButton :disabled="busy" @click="edit('UPDATE')">更正数量或日期</ElButton><ElButton :disabled="busy" @click="edit('DELETE')">作废整次凭证</ElButton></template>
        <template v-else><ElButton :disabled="busy" @click="editing = ''">放弃修改</ElButton><ElButton type="primary" :loading="busy" @click="confirm">{{ editing === 'DELETE' ? '确认作废整次凭证' : '保存更正' }}</ElButton></template>
      </template>
    </template>
  </AppWindowDialog>
</template>

<style scoped>
.record-quantity { width: 140px; }
.record-quantity-input :deep(.el-input__wrapper) { position: relative; padding-inline: 2em; }
.record-quantity-input :deep(.el-input__suffix) { position: absolute; inset-inline-end: 8px; }
</style>
