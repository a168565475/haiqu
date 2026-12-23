<script setup lang="ts">
import type { EntryLine, ReportRow } from '../report-rows';
import { injectReportForm } from '../use-report-form';

/** 多人工序的浮层：每名员工一栏，栏内是他的各条明细 */
defineProps<{ row: ReportRow }>();
defineSlots<{ default: (scope: { entry: EntryLine; employeeName: string }) => unknown }>();
const { employeeName } = injectReportForm();
</script>

<template>
  <div class="employee-columns">
    <div v-for="employee in row.employees" :key="employee.id" class="employee-column" data-testid="employee-column">
      <strong class="truncate font-500" :title="employeeName(employee.id)">{{ employeeName(employee.id) }}</strong>
      <template v-for="entry in employee.entries" :key="entry.key">
        <slot :entry="entry" :employee-name="employeeName(employee.id)" />
      </template>
    </div>
  </div>
</template>

<style scoped lang="scss">
.employee-columns {
  display: flex;
  max-width: calc(100vw - 64px);
  gap: 12px;
  padding: 1px;
  overflow-x: auto;
}

.employee-column {
  display: grid;
  width: 104px;
  flex: none;
  align-content: start;
  gap: 8px;
}
</style>
