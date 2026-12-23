<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { ArrowDown } from '@element-plus/icons-vue'
import ReceiptQuantityInput from '@/components/inventory/ReceiptQuantityInput.vue'
import { validSetCount } from '@/utils/materialIssueQuantities'
import { focusTableInputBelow } from '@/utils/tableInputFocus'

const props = defineProps<{
  group: '辅料' | '裁片' | '车缝' | '车缝入库' | '裁片入库' | '材料发出' | '外发入库'
  colors: Map<string, string>
  units: Map<string, string>
  orderCounts: Map<string, string>
  modelValue: Record<string, string>
  disabled?: boolean
  disabledIds?: Set<string>
}>()
const emit = defineEmits<{ 'update:modelValue': [counts: Record<string, string>] }>()
const receipt = computed(() => props.group !== '辅料' && props.group !== '裁片' && props.group !== '车缝')
const options = computed(() => [...props.colors].filter(([id]) => id in props.modelValue))
const colorRows = computed(() => options.value.map(([id, label]) => {
  const count = props.orderCounts.get(id)
  return { id, label, order: count ? Number(count).toLocaleString('zh-CN') : '—' }
}))
const single = computed(() => options.value.length === 1 ? options.value[0] : undefined)
const blocked = computed(() => props.disabled || options.value.every(([id]) => props.disabledIds?.has(id)))
const countError = (id: string) => props.modelValue[id] && !validSetCount(props.modelValue[id]!) ? '请输入 1 至 2147483647 的整数' : ''
const invalid = computed(() => options.value.find(([id]) => countError(id)))
const summary = computed(() => {
  const ids = options.value.map(([id]) => id).filter(id => !props.disabledIds?.has(id))
  const filled = ids.filter(id => validSetCount(props.modelValue[id]!))
  if (!filled.length) return '分色填写'
  const units = new Set(ids.map(id => props.units.get(id)))
  if (filled.length < ids.length || units.size > 1) return `已填 ${filled.length}/${ids.length} 色`
  return filled.reduce((sum, id) => sum + Number(props.modelValue[id]), 0).toLocaleString('zh-CN') + ' ' + (props.units.get(ids[0]!) || '')
})
function change(id: string, value: string) {
  if (props.disabled || props.disabledIds?.has(id)) return
  emit('update:modelValue', { ...props.modelValue, [id]: value.trim() })
}
const open = ref(false)
const field = ref<HTMLElement>()
const panel = ref<HTMLElement>()
watch(blocked, disabled => { if (disabled) open.value = false })
async function focusEntry() {
  if (blocked.value || !field.value?.isConnected) return
  field.value.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
  open.value = true
  await nextTick()
  // 弹层打开后，等表格列注册完成再定位可填写的行。
  await nextTick()
  const inputs = Array.from(panel.value?.querySelectorAll<HTMLInputElement>('input:enabled') || [])
  const input = inputs.find(el => !el.value) || inputs[0]
  input?.focus()
  input?.select()
}
defineExpose({ focusEntry })
</script>

<template>
  <div v-if="options.length" ref="field" class="reference-set-field" :class="{ 'receipt-set-field': receipt }">
    <span v-if="!receipt">{{ single ? single[1] + ' · ' : '' }}按订单</span>
    <template v-if="single">
      <ElInput :model-value="modelValue[single[0]]" :disabled="blocked" inputmode="numeric" :aria-label="group === '辅料' ? '按订单' : group + '按订单'"
        @update:model-value="change(single[0], $event)" />
      <span>{{ units.get(single[0]) }}</span>
    </template>
    <ElPopover v-else v-model:visible="open" :disabled="blocked" trigger="click" placement="bottom-end" :width="400"
      :popper-style="{ padding: '6px', maxWidth: 'calc(100vw - 20px)' }">
      <template #reference>
        <ElButton class="color-count-trigger" :disabled="blocked" :aria-label="group + (receipt ? '各色订单套数' : '各色按订单数量')">
          {{ summary }}<ElIcon class="el-icon--right"><ArrowDown /></ElIcon>
        </ElButton>
      </template>
      <div ref="panel" class="color-quantities" @keydown.down.enter="focusTableInputBelow">
        <ElTable :data="colorRows" row-key="id" border :max-height="320" class="erp-table-editor">
          <ElTableColumn prop="label" label="产品颜色" min-width="100" show-overflow-tooltip />
          <ElTableColumn prop="order" label="订单套数" align="right" width="106" />
          <ElTableColumn label="本次填写" align="right" width="134">
            <template #default="{ row }">
              <ReceiptQuantityInput :model-value="modelValue[row.id] || ''" inputmode="numeric" enterkeyhint="next"
                :disabled="disabled || disabledIds?.has(row.id)" :error="countError(row.id)"
                :aria-label="receipt ? row.label + '订单套数' : group + row.label + '按订单数量'"
                placeholder="填写数量" @update:model-value="change(row.id, $event)">
                <template #suffix>{{ units.get(row.id) }}</template>
              </ReceiptQuantityInput>
            </template>
          </ElTableColumn>
        </ElTable>
      </div>
    </ElPopover>
    <span v-if="single && invalid" role="alert">{{ invalid[1] }}{{ countError(invalid[0]) }}</span>
  </div>
</template>

<style scoped>
.reference-set-field { display: flex; align-items: center; gap: 6px; font-size: 14px; white-space: nowrap; }
.receipt-set-field { display: inline-flex; vertical-align: middle; margin-left: 8px; }
.reference-set-field :deep(.el-input) { width: 108px; }
.reference-set-field [role=alert] { color: var(--erp-color-danger); }
.color-count-trigger { min-width: 112px; }
.color-quantities :deep(.el-table .cell) { padding: 0 10px; }
.color-quantities :deep(.el-table td) { height: 40px; padding: 0; }
.color-quantities :deep(.el-input__inner) { text-align: right; }
.color-quantities :deep(.el-input__suffix) { margin-left: 4px; }
</style>
