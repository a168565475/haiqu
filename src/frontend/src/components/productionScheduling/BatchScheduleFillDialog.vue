<script setup lang="ts">
import { ref, watch } from 'vue'

import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import SchedulePlanFields from './SchedulePlanFields.vue'
import { craftFields, milestoneFields, productPlan, type BatchPlanFields, type PlanCraftOption } from './productPlan'

const props = defineProps<{ modelValue: boolean; crafts: PlanCraftOption[]; selectedCount: number }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; apply: [value: BatchPlanFields] }>()
const form = ref(productPlan())
const start = ref<string | null>(null)
const end = ref<string | null>(null)
watch(() => props.modelValue, visible => {
  if (visible) {
    form.value = productPlan()
    start.value = end.value = null
  }
})
function apply() {
  const value: BatchPlanFields = {}
  if (start.value) value.planned_start_date = start.value
  if (end.value) value.planned_end_date = end.value
  for (const { key } of milestoneFields) {
    if (form.value[key]) value[key] = form.value[key]
  }
  for (const { key } of craftFields) {
    if (form.value[key].length) value[key] = [...form.value[key]]
  }
  emit('apply', value)
  emit('update:modelValue', false)
}
</script>

<template>
  <AppWindowDialog :model-value="modelValue" :title="`批量填入（已选择 ${selectedCount} 项）`" :width="700" :height="496" destroy-on-close class="schedule-batch-dialog" @update:model-value="emit('update:modelValue', $event)">
    <SchedulePlanFields v-model:start="start" v-model:end="end" :plan="form" :crafts="crafts" :selected-count="selectedCount"
      @change="Object.assign(form, $event)" />
    <p>留空的项目保留各任务原值。</p>
    <template #footer><ElButton @click="emit('update:modelValue', false)">取消</ElButton><ElButton type="primary" :disabled="selectedCount === 0" @click="apply">确认选择</ElButton></template>
  </AppWindowDialog>
</template>
