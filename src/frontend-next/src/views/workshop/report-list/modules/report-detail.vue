<script setup lang="ts">
import { computed } from 'vue';
import { formatWageMoney } from '@/utils/wageMoney';
import TitleCell from '@/components/list/title-cell.vue';
import type { WorkReport, WorkReportLine } from '@/types/workshopReporting';
import { progressPercent, quantityText } from '../report-format';

/** 右侧：所选一次报工的资料和工序明细 */
const props = defineProps<{
  report: WorkReport | null;
  workshopName?: string;
  loading: boolean;
  canEdit: boolean;
}>();
const emit = defineEmits<{ edit: [report: WorkReport]; remove: [report: WorkReport] }>();

/** 只有金工管件有切割长度，只有装配分生产线，别的车间不占位置 */
const showCuttingLength = computed(() => props.report?.workshop.name === '金工车间');
const showProductionLine = computed(
  () => props.report?.workshop.name === '装配车间' || props.report?.lines.some(line => line.production_line) || false
);

const facts = computed(() => {
  const { report } = props;
  if (!report) return [];
  const { product } = report;
  return [
    { label: '产品名称', value: product.name || '—' },
    ...(product.code ? [{ label: '产品编码', value: product.code }] : []),
    { label: '产品编号', value: product.number || '—' },
    { label: '生产日期', value: report.production_date },
    { label: '工艺', value: report.scope_craft?.name || '—' },
    { label: '录入人', value: report.recorder || '—' }
  ];
});

const employeeNote = (line: WorkReportLine) => {
  if (!showProductionLine.value) return '';
  return line.production_line ? `${line.production_line}线` : '—';
};
const partNote = (line: WorkReportLine) => {
  if (!showCuttingLength.value) return '';
  const length = line.cutting_length_mm ?? '—';
  return `切割长度 ${length === '—' ? length : `${length} mm`}`;
};
</script>

<template>
  <section class="min-h-0 min-w-0 flex-col" aria-label="所选报工明细">
    <header v-if="report" class="flex shrink-0 items-start gap-16px px-16px py-10px">
      <div class="min-w-0 flex-1">
        <div class="flex-y-center gap-12px">
          <h2 class="text-15px font-600 leading-24px">{{ report.production_task.task_number || '—' }}</h2>
          <span class="text-secondary">{{ workshopName || '—' }} · {{ report.line_count }} 条明细</span>
        </div>
        <dl class="mt-4px flex flex-wrap gap-x-24px gap-y-4px" data-testid="work-report-facts">
          <div v-for="fact in facts" :key="fact.label" class="flex gap-8px">
            <dt class="shrink-0 text-secondary">{{ fact.label }}</dt>
            <dd>{{ fact.value }}</dd>
          </div>
        </dl>
      </div>
      <div class="flex-y-center shrink-0 gap-16px">
        <span>
          <span class="mr-8px text-secondary">本次金额</span>
          <strong class="text-18px font-600">{{ formatWageMoney(report.total_amount) }}</strong>
        </span>
        <ElButton v-if="canEdit" data-testid="edit-work-report" @click="emit('edit', report)">编辑</ElButton>
        <ElButton
          v-if="report.can_delete"
          class="ml-0!"
          type="danger"
          plain
          data-testid="delete-work-report"
          @click="emit('remove', report)"
        >
          删除
        </ElButton>
      </div>
    </header>
    <div v-loading="loading" class="min-h-0 flex-1 border-line border-solid" :class="{ 'border-t-1': report }">
      <ElTable
        v-if="report"
        :key="report.id"
        :data="report.lines"
        row-key="id"
        height="100%"
        class="report-lines"
        data-testid="work-report-lines"
      >
        <ElTableColumn :label="showProductionLine ? '员工 / 生产线' : '员工'" :width="showProductionLine ? 116 : 92">
          <template #default="{ row }"><TitleCell :title="row.employee_name" :note="employeeNote(row)" /></template>
        </ElTableColumn>
        <ElTableColumn prop="operation_name" label="工序" min-width="80" show-overflow-tooltip />
        <ElTableColumn label="名称 / 部位" min-width="130">
          <template #default="{ row }"><TitleCell :title="row.display_name" :note="partNote(row)" /></template>
        </ElTableColumn>
        <ElTableColumn label="订单数量" width="72" align="right">
          <template #default="{ row }">{{ quantityText(row.order_quantity_snapshot) }}</template>
        </ElTableColumn>
        <ElTableColumn label="需完成次数" width="84" align="right">
          <template #default="{ row }">{{ quantityText(row.required_quantity) }}</template>
        </ElTableColumn>
        <ElTableColumn label="本次完成" width="72" align="right">
          <template #default="{ row }">{{ quantityText(row.quantity) }}</template>
        </ElTableColumn>
        <ElTableColumn label="累计进度" width="124">
          <template #default="{ row }">
            <div v-if="row.required_quantity !== null" class="py-5px text-12px leading-18px">
              <div class="flex justify-between">
                <span>已报 {{ quantityText(row.cumulative_quantity) }}</span>
                <span>{{ progressPercent(row) }}%</span>
              </div>
              <ElProgress :percentage="progressPercent(row)" :stroke-width="4" :show-text="false" />
            </div>
            <span v-else class="text-secondary">待配置</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="工价" width="64" align="right">
          <template #default="{ row }">{{ formatWageMoney(row.unit_price) }}</template>
        </ElTableColumn>
        <ElTableColumn label="金额" width="76" align="right">
          <template #default="{ row }">
            <strong class="font-500">{{ formatWageMoney(row.amount) }}</strong>
          </template>
        </ElTableColumn>
      </ElTable>
      <div v-else-if="!loading" class="h-full flex-center text-secondary">请选择一条报工记录查看明细</div>
    </div>
  </section>
</template>

<style scoped lang="scss">
.report-lines {
  :deep(.cell) {
    padding: 0 8px;
  }

  :deep(th:first-child .cell),
  :deep(td:first-child .cell) {
    padding-left: 16px;
  }
}
</style>
