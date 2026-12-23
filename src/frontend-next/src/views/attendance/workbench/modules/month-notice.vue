<script setup lang="ts">
import { computed } from 'vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { QuickSyncResult, WorkbenchMatrixData, WorkbenchSummary } from '@/types/attendance';
import { shanghaiDateTime } from '../../attendancePresentation';
import { formatMoney } from '../../components/amount';

/** 标题下面的汇总数字、提交状态和同步结果 */
const props = defineProps<{
  matrix: WorkbenchMatrixData | null;
  summary?: WorkbenchSummary;
  isPastMonth: boolean;
  canSeePay: boolean;
  receipt: QuickSyncResult | null;
}>();
const emit = defineEmits<{ closeReceipt: [] }>();

const figures = computed(() => {
  const { summary } = props;
  if (!summary) return [];
  const showPay = props.canSeePay && summary.total_salary !== null && summary.total_salary !== undefined;
  return [
    { label: '员工', value: `${summary.employee_count} 人` },
    { label: '出勤', value: `${summary.total_attendance_days} 人天` },
    { label: '工时', value: `${summary.total_hours} 小时` },
    { label: '异常', value: `${summary.abnormal_employees} 人`, warn: summary.abnormal_employees > 0 },
    ...(showPay ? [{ label: '估算工资', value: `¥${formatMoney(summary.total_salary)}` }] : [])
  ];
});

const submission = computed(() => {
  const { matrix, isPastMonth } = props;
  if (!matrix || !isPastMonth) return null;
  const record = matrix.submission;
  if (!record?.submitted) return { tone: 'waiting' as const, label: '核对中（未提交财务）' };
  return {
    tone: 'done' as const,
    label: `已提交财务（${record.submitted_by_name} · ${shanghaiDateTime(record.submitted_at)}）`
  };
});
</script>

<template>
  <div v-if="matrix" class="flex flex-wrap items-center gap-x-20px gap-y-6px">
    <dl v-if="figures.length" class="month-stats flex flex-wrap gap-x-20px gap-y-4px">
      <div v-for="item in figures" :key="item.label" class="flex items-baseline gap-6px">
        <dt class="text-secondary">{{ item.label }}</dt>
        <dd class="text-15px font-600 tabular-nums" :class="{ 'text-danger': item.warn }">{{ item.value }}</dd>
      </div>
    </dl>
    <StatusTag v-if="submission" v-bind="submission" />
    <span v-if="matrix.last_synced_at" class="ml-auto text-secondary">
      最近同步：{{ shanghaiDateTime(matrix.last_synced_at) }}
    </span>
  </div>
  <ElAlert v-if="receipt" type="success" show-icon @close="emit('closeReceipt')">
    <template #title>
      {{ receipt.month }} 同步完成：考勤 {{ receipt.scanned_members }} 人、原始打卡 {{ receipt.raw_count }} 条
      <template v-if="receipt.employee_sync">
        ；企微员工 {{ receipt.employee_sync.total_directory_members }} 人（自动新建 ERP 员工
        {{ receipt.employee_sync.created_employees }} 人，更新绑定 {{ receipt.employee_sync.updated_bindings }} 人）
      </template>
    </template>
  </ElAlert>
</template>
