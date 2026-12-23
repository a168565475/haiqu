<script setup lang="ts">
import type { WorkbenchEmployeeRow } from '@/types/attendance';
import SheetFrame from '../../components/sheet-frame.vue';
import type { DayColumn } from '../month-view';
import MonthRow from './month-row.vue';

/** 一人一行、一天一格；点格子处理当天，点工资看明细 */
defineProps<{
  employees: WorkbenchEmployeeRow[];
  columns: DayColumn[];
  canSeePay: boolean;
  canWrite: boolean;
  busy: boolean;
}>();
const emit = defineEmits<{
  openDay: [emp: WorkbenchEmployeeRow, ymd: string];
  openSalary: [emp: WorkbenchEmployeeRow];
}>();
</script>

<template>
  <SheetFrame class="month-table" :class="{ 'with-pay': canSeePay }" label="员工考勤月表" :busy="busy">
    <thead>
      <tr>
        <th class="is-name col-name">姓名</th>
        <th v-for="column in columns" :key="column.ymd" class="col-day" :class="{ 'is-rest': column.isRest }">
          <span class="block">{{ column.day }}</span>
          <small class="block text-12px font-400">{{ column.weekday }}</small>
        </th>
        <th class="is-end col-total">出勤汇总</th>
        <th v-if="canSeePay" class="is-end col-salary" title="点击金额查看明细或调整工资">估算工资（元）</th>
      </tr>
    </thead>
    <tbody>
      <MonthRow
        v-for="emp in employees"
        :key="emp.user_id"
        :emp="emp"
        :columns="columns"
        :can-see-pay="canSeePay"
        :can-write="canWrite"
        @open-day="emit('openDay', emp, $event)"
        @open-salary="emit('openSalary', emp)"
      />
    </tbody>
  </SheetFrame>
</template>

<style scoped lang="scss">
.month-table {
  --total-width: 88px;
  --pay-width: 0px;
  --rest-background: color-mix(in srgb, var(--erp-color-success) 9%, var(--erp-color-surface));

  &.with-pay {
    --pay-width: 124px;
  }

  :deep(.col-name) {
    width: 116px;
    min-width: 116px;
  }

  :deep(.col-day) {
    min-width: 50px;
    padding: 4px 2px;
    text-align: center;
  }

  :deep(.col-total) {
    right: var(--pay-width);
    width: var(--total-width);
    min-width: var(--total-width);
    text-align: center;
  }

  :deep(.col-salary) {
    width: var(--pay-width);
    min-width: var(--pay-width);
    text-align: right;
  }

  :deep(.is-rest) {
    background: var(--rest-background);
  }
}
</style>
