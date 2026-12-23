<script setup lang="ts">
import { computed } from 'vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { PayrollMonthResponse } from '@/types/attendance';
import { shanghaiDateTime } from '../../attendancePresentation';
import { formatMoney } from '../../components/amount';
import type { summarize } from '../payroll-amounts';

/** 工资表状态、考勤是否已交、发薪日和合计 */
const props = defineProps<{
  data: PayrollMonthResponse;
  summary: ReturnType<typeof summarize>;
  isPastMonth: boolean;
  editable: boolean;
  busy: boolean;
  payDateChanged: boolean;
}>();
const payDate = defineModel<string>('payDate', { required: true });

const batchTag = computed(
  () =>
    ({
      DRAFT: { label: '草稿核算', tone: 'waiting' as const },
      CONFIRMED: { label: '已核对锁定', tone: 'active' as const },
      PAID: { label: '已发放', tone: 'done' as const }
    })[props.data.batch.status]
);
const attendanceTag = computed(() => {
  if (!props.isPastMonth) return null;
  const record = props.data.attendance_submission;
  if (!record?.submitted) return { tone: 'waiting' as const, label: '考勤：行政核对中' };
  return {
    tone: 'done' as const,
    label: `考勤已提交（${record.submitted_by_name} · ${shanghaiDateTime(record.submitted_at)}）`
  };
});
const figures = computed(() => {
  const { summary } = props;
  const withheld = summary.social_security_total + summary.income_tax_total;
  return [
    { key: 'count', label: '发薪', value: `${summary.employee_count} 人` },
    { key: 'gross', label: '应发(税前)', value: `¥${formatMoney(summary.gross_salary_total)}` },
    { key: 'withheld', label: '社保+个税', value: `-¥${formatMoney(withheld)}` },
    { key: 'net', label: '实发合计', value: `¥${formatMoney(summary.net_salary_total)}` },
    {
      key: 'cost',
      label: '公司总成本',
      value: `¥${formatMoney(summary.company_total_cost)}`,
      title: '应发工资合计 + 公司承担社保合计'
    }
  ];
});
</script>

<template>
  <div class="flex flex-wrap items-center gap-x-20px gap-y-8px">
    <dl class="flex flex-wrap gap-x-20px gap-y-4px">
      <div
        v-for="item in figures"
        :key="item.key"
        class="flex items-baseline gap-6px"
        :data-figure="item.key"
        :title="item.title"
      >
        <dt class="text-secondary">{{ item.label }}</dt>
        <dd class="text-15px font-600 tabular-nums">{{ item.value }}</dd>
      </div>
    </dl>
    <div class="flex items-center gap-8px">
      <span class="text-secondary">发薪日</span>
      <ElDatePicker
        v-if="editable"
        v-model="payDate"
        class="!w-136px"
        aria-label="实际发薪日"
        type="date"
        value-format="YYYY-MM-DD"
        :clearable="false"
        :editable="false"
        :disabled="busy"
      />
      <span v-else>{{ data.batch.pay_date }}</span>
      <span v-if="payDateChanged" class="text-warning">请刷新考勤并重算</span>
    </div>
    <StatusTag v-bind="batchTag" />
    <StatusTag v-if="attendanceTag" v-bind="attendanceTag" />
  </div>
</template>
