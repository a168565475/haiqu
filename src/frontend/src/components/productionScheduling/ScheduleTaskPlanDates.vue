<script setup lang="ts">
const start = defineModel<string | null>('start', { required: true })
const end = defineModel<string | null>('end', { required: true })
defineProps<{ taskNumber?: string }>()
</script>

<template>
  <div class="task-plan-dates" role="group" :aria-label="taskNumber || '任务计划日期'">
    <strong v-if="taskNumber">{{ taskNumber }}</strong>
    <label><span>计划开工日期</span><ElDatePicker v-model="start" type="date" value-format="YYYY-MM-DD" aria-label="计划开工日期" placeholder="选择日期" :value-on-clear="() => null" /></label>
    <label><span>计划完工日期</span><ElDatePicker v-model="end" type="date" value-format="YYYY-MM-DD" aria-label="计划完工日期" placeholder="选择日期" :value-on-clear="() => null" /></label>
  </div>
</template>

<style scoped>
.task-plan-dates { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 20px; padding: 8px 0; }
.task-plan-dates label { display: inline-flex; align-items: center; gap: 8px; }
.task-plan-dates :deep(.el-date-editor) { width: 150px; }
</style>
