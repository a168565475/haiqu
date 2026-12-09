<script setup lang="ts">
import { craftFields, milestoneFields, type PlanCraftOption, type ProductPlan } from './productPlan'

defineProps<{ taskNumber?: string; selectedCount: number; plan: Partial<ProductPlan>; crafts: PlanCraftOption[] }>()
const emit = defineEmits<{ change: [fields: Partial<ProductPlan>] }>()
const start = defineModel<string | null>('start', { required: true })
const end = defineModel<string | null>('end', { required: true })
</script>

<template>
  <section class="schedule-plan-fields" :aria-label="taskNumber || '排产日期和工艺'">
    <header><h3>{{ taskNumber ? taskNumber + ' · ' : '' }}排产日期和工艺</h3><span>同步到已选的 {{ selectedCount }} 个产品</span></header>
    <div class="plan-grid" role="group" aria-label="排产日期">
      <label><span>计划开工日期</span><ElDatePicker v-model="start" :disabled="!selectedCount" type="date" value-format="YYYY-MM-DD" aria-label="计划开工日期" placeholder="选择日期" :value-on-clear="() => null" /></label>
      <label><span>计划完工日期</span><ElDatePicker v-model="end" :disabled="!selectedCount" type="date" value-format="YYYY-MM-DD" aria-label="计划完工日期" placeholder="选择日期" :value-on-clear="() => null" /></label>
      <label v-for="field in milestoneFields" :key="field.key">
        <span>{{ field.label }}</span>
        <ElDatePicker :model-value="plan[field.key]" :disabled="!selectedCount" type="date" value-format="YYYY-MM-DD"
          :aria-label="field.label" :placeholder="plan[field.key] === undefined ? '各产品不同' : '选择日期'"
          popper-class="schedule-date-popper" @update:model-value="(value: string | null) => emit('change', { [field.key]: value || '' })" />
      </label>
    </div>
    <div class="plan-grid" role="group" aria-label="排产工艺">
      <div v-for="field in craftFields" :key="field.key" class="plan-craft">
        <label>
          <span>{{ field.label }}</span>
          <ElSelect :model-value="plan[field.key] ?? []" :aria-label="field.label" :disabled="!selectedCount"
            multiple collapse-tags collapse-tags-tooltip :placeholder="plan[field.key] === undefined ? '各产品不同' : '选择' + field.label"
            popper-class="schedule-craft-popper" @update:model-value="(ids: string[]) => emit('change', { [field.key]: ids })">
            <ElOption v-for="craft in crafts.filter(option => option.craft_type === field.type)" :key="craft.id"
              :label="craft.name" :value="craft.id" :disabled="craft.disabled" />
          </ElSelect>
        </label>
        <ElButton v-if="plan[field.key] === undefined" link :disabled="!selectedCount" :aria-label="'统一清空' + field.label"
          @click="emit('change', { [field.key]: [] })">统一清空</ElButton>
      </div>
    </div>
  </section>
</template>

<style scoped>
.schedule-plan-fields { padding: 16px 0; }
.schedule-plan-fields header { display: flex; flex-wrap: wrap; gap: 6px 14px; align-items: baseline; margin-bottom: 12px; }
.schedule-plan-fields h3 { margin: 0; font-size: 16px; }
.schedule-plan-fields header span { color: var(--erp-color-text-secondary); font-size: 12px; }
.plan-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 230px), 1fr)); gap: 12px 18px; }
.plan-grid + .plan-grid { margin-top: 14px; }
.plan-grid label { display: grid; grid-template-columns: max-content minmax(0, 1fr); align-items: center; gap: 8px; font-size: 13px; }
.plan-grid :deep(.el-date-editor), .plan-grid :deep(.el-select) { width: 100%; min-width: 0; }
.plan-craft { display: flex; align-items: center; gap: 6px; }
.plan-craft label { min-width: 0; flex: 1; }
</style>
