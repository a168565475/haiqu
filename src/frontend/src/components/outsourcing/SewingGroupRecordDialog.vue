<script setup lang="ts">
import { computed, ref } from 'vue'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import SewingProductSelect from './SewingProductSelect.vue'
import type { SewingGroupCorrection, SewingGroupRecord } from '@/types/sewingPlanOperations'
import type { TubeOrderDetail } from '@/types/tubeOutsourcing'
import { compactDecimal } from '@/utils/compactDecimal'
import { sewingMemberLabel, wholeTubeQuantity } from '@/utils/tubeOutsourcing'
import { createClientUuid } from '@/utils/clientUuid'

const props = defineProps<{ record: SewingGroupRecord; members: TubeOrderDetail[]; order: TubeOrderDetail; warehouse: boolean; busy: boolean; issue: string }>()
const emit = defineEmits<{ close: []; correct: [payload: SewingGroupCorrection] }>()
const editing = ref<'' | 'UPDATE' | 'DELETE'>('')
const date = ref(props.record.business_date)
const values = ref<Record<string,string>>({})
const issue = ref('')
const dispatch = computed(() => props.record.record_kind === 'DISPATCH')
const records = computed(() => props.record.products.map(link => {
  const member = props.members.find(m => m.id === link.plan_id)
  const product = props.order.sewing_products?.find(m => m.id === link.plan_id)
  const label = product ? sewingMemberLabel(product) : '—'
  const sent = dispatch.value ? member?.dispatch_records?.find(r => r.id === link.record_id) : undefined
  const received = !dispatch.value ? member?.receipt_records?.find(r => r.id === link.record_id) : undefined
  const lines = sent ? sent.lines.map(line => ({ id: line.component_identity, name: line.part_name || '—', unit: line.unit || '', quantity: line.quantity,
    factory: line.factory_name, source: [line.processor_source?.factory_name, line.processor_source?.order_number, sent.zone_name].filter(Boolean).join(' / ') }))
    : (received?.lines || []).map(line => ({ id: line.component_identity, name: line.part_name || '—', unit: line.unit || '', quantity: line.received_quantity,
      factory: member?.lines.find(l => l.id === line.order_line_id)?.factory_name || '—', source: [received?.warehouse_name,line.zone_name].filter(Boolean).join(' / ') }))
  return { id: link.record_id, planId: link.plan_id,
    label, number: sent?.order_number || received?.receipt_number, lines }
}))
const products = computed(() => [...new Map(records.value.map(r => [r.planId, { id: r.planId, label: r.label }])).values()])
const selectedProduct = ref(props.record.products[0]?.plan_id || '')
const visibleRecords = computed(() => records.value.filter(r => r.planId === selectedProduct.value))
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
  <AppWindowDialog :model-value="true" :title="dispatch ? '材料发出凭证' : '部位入库凭证'" :width="1800" class="tube-outsourcing-detail-dialog plan-record-dialog" :show-close="!busy" :close-on-click-modal="!busy" :close-on-press-escape="!busy" @update:model-value="value => !value && !busy && emit('close')">
    <p>{{ order.task_number }} · {{ record.record_number }} · {{ record.business_date }} · {{ record.remark }}</p>
    <ElAlert v-if="issue || props.issue" :title="issue || props.issue" type="warning" :closable="false" />
    <ElAlert v-if="editing === 'DELETE'" type="warning" title="作废整次凭证将一并撤销下列产品及本次整单辅料，恢复相应数量和库存。" :closable="false" />
    <label v-if="editing === 'UPDATE'" class="form-field"><span>业务日期</span><ElDatePicker v-model="date" type="date" value-format="YYYY-MM-DD" aria-label="调整业务日期" :disabled="busy" /></label>
    <SewingProductSelect v-model="selectedProduct" :products="products" label="凭证产品颜色" :disabled="busy" />
    <section v-if="visibleRecords.length" :aria-label="visibleRecords[0]?.label">
      <section v-for="r in visibleRecords" :key="r.id"><h3>{{ r.number || '原凭证资料不可用' }}</h3>
        <div class="tube-detail-table-wrap"><table class="tube-detail-table"><thead><tr><th>{{ dispatch ? '裁片 / 部位' : '回货部位' }}</th><th>加工厂</th><th>{{ dispatch ? '来源 / 库区' : '入库库区' }}</th><th>数量</th></tr></thead>
          <tbody><tr v-for="l in r.lines" :key="l.id"><td>{{ l.name }}</td><td>{{ l.factory }}</td><td>{{ l.source || '—' }}</td>
            <td><ElInput v-if="editing === 'UPDATE'" v-model="values[r.id + ':' + l.id]" :disabled="busy" :aria-label="r.label + ' ' + l.name + '更正数量'" /><template v-else>{{ compactDecimal(l.quantity) }}</template> {{ l.unit }}</td>
          </tr></tbody></table></div>
      </section>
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
