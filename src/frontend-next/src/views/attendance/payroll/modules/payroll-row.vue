<script setup lang="ts">
import { computed } from 'vue';
import type { PayType, PayrollItemRow } from '@/types/attendance';
import { formatMoney } from '../../components/amount';
import { amountNote, calcLocalGross, calcLocalNet } from '../payroll-amounts';
import type { AmountKey } from '../payroll-amounts';
import AmountCell from './amount-cell.vue';

/** 一个人的工资；不在屏幕上的行只占位 */
const props = defineProps<{ item: PayrollItemRow; editable: boolean; showEditors: boolean }>();
const emit = defineEmits<{
  amount: [key: AmountKey, value: number];
  remark: [value: string];
  saveRemark: [];
  resetTax: [];
}>();

const payTypeLabels: Record<PayType, string> = { HOURLY: '计时', PIECE: '计件', MIXED: '计时+计件' };
const earnings: Array<{ key: AmountKey; label: string; step: number; min?: number }> = [
  { key: 'base_salary', label: '基础工资', step: 100, min: 0 },
  { key: 'piece_work_amount', label: '计件工资', step: 100, min: 0 },
  { key: 'bonus_amount', label: '奖金', step: 50 },
  { key: 'overtime_amount', label: '加班费', step: 50, min: 0 },
  { key: 'full_attendance_bonus', label: '全勤奖', step: 50, min: 0 },
  { key: 'attendance_deduction', label: '考勤扣款', step: 10, min: 0 },
  { key: 'fine_amount', label: '罚款', step: 10, min: 0 }
];
const deductions: typeof earnings = [
  { key: 'social_security_amount', label: '社保(个人)', step: 50, min: 0 },
  { key: 'income_tax_amount', label: '个人所得税', step: 10, min: 0 },
  { key: 'post_tax_deduction', label: '预支', step: 50, min: 0 }
];

const attendance = computed(() =>
  [
    { text: '旷', count: props.item.absent_days, warn: true },
    { text: '假', count: props.item.leave_days },
    { text: '缺', count: props.item.missing_count, warn: true },
    { text: '迟', count: props.item.late_count },
    { text: '早', count: props.item.early_count }
  ].filter(note => note.count > 0)
);
const cellProps = (field: (typeof earnings)[number]) => ({
  value: props.item[field.key],
  label: `${props.item.employee_name}${field.label}`,
  step: field.step,
  min: field.min,
  disabled: !props.editable,
  note: amountNote(props.item, field.key)
});
</script>

<template>
  <tr>
    <td class="is-name">
      <span class="block truncate font-600">
        {{ item.employee_name }}
        <small class="ml-4px text-12px text-secondary font-400">{{ payTypeLabels[item.pay_type] }}</small>
      </span>
      <small class="block truncate text-12px text-secondary" :title="item.department_name">
        {{ item.department_name || '—' }}
      </small>
    </td>
    <template v-if="showEditors">
      <td>
        <span class="block whitespace-nowrap">{{ item.attendance_days }} 天 / {{ item.total_hours }}h</span>
        <small v-if="attendance.length" class="block whitespace-nowrap text-12px">
          <span
            v-for="note in attendance"
            :key="note.text"
            class="mr-6px"
            :class="note.warn ? 'text-danger' : 'text-warning'"
          >
            {{ note.text }}{{ note.count }}
          </span>
        </small>
      </td>
      <AmountCell
        v-for="field in earnings"
        :key="field.key"
        v-bind="cellProps(field)"
        @change="emit('amount', field.key, $event)"
      />
      <td class="is-number font-600">¥{{ formatMoney(calcLocalGross(item)) }}</td>
      <AmountCell
        v-for="field in deductions"
        :key="field.key"
        v-bind="cellProps(field)"
        @change="emit('amount', field.key, $event)"
      >
        <ElButton
          v-if="field.key === 'income_tax_amount' && item.manual_income_tax && editable"
          link
          type="primary"
          size="small"
          title="当前为手工税额，点击恢复累计预扣法自动计算"
          @click="emit('resetTax')"
        >
          重算
        </ElButton>
      </AmountCell>
      <td>
        <ElInput
          :model-value="item.remark"
          :aria-label="`${item.employee_name}备注`"
          maxlength="500"
          placeholder="备注"
          :disabled="!editable"
          @update:model-value="emit('remark', $event)"
          @blur="emit('saveRemark')"
        />
      </td>
      <td class="is-end is-number font-600">¥{{ formatMoney(calcLocalNet(item)) }}</td>
    </template>
    <td v-else colspan="14" aria-hidden="true"></td>
  </tr>
</template>

<style scoped>
tr {
  height: 56px;
}
</style>
