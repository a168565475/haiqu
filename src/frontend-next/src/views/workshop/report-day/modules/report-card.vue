<script setup lang="ts">
import { computed } from 'vue';
import { compactDecimal } from '@/utils/compactDecimal';
import PagePanel from '@/components/page/page-panel.vue';
import type { WorkReport } from '@/types/workshopReporting';

/** 一次报工：资料一行，工序明细一张表 */
const props = defineProps<{ report: WorkReport; canEdit: boolean }>();
const emit = defineEmits<{ edit: []; remove: [] }>();

const facts = computed(() => [
  { label: '产品名称', value: props.report.product.name },
  { label: '产品编号', value: props.report.product.number },
  { label: '车间', value: props.report.workshop.name },
  { label: '录入人', value: props.report.recorder },
  { label: '最后修改', value: props.report.updated_by }
]);
/** 只有装配分生产线 */
const showProductionLine = computed(
  () => props.report.workshop.name === '装配车间' || props.report.lines.some(line => line.production_line)
);
</script>

<template>
  <PagePanel :title="report.production_task.task_number || '—'" :note="report.report_number" flush>
    <template #actions>
      <span class="text-secondary">金额</span>
      <strong class="mr-8px text-16px font-600">¥{{ compactDecimal(report.total_amount) }}</strong>
      <ElButton v-if="canEdit" @click="emit('edit')">编辑</ElButton>
      <ElButton v-if="report.can_delete" type="danger" plain @click="emit('remove')">删除</ElButton>
    </template>
    <dl class="flex flex-wrap gap-x-32px gap-y-4px border-b-1 border-line border-solid px-16px py-8px">
      <div v-for="fact in facts" :key="fact.label" class="flex gap-8px">
        <dt class="text-secondary">{{ fact.label }}</dt>
        <dd>{{ fact.value || '—' }}</dd>
      </div>
    </dl>
    <ElTable :data="report.lines" row-key="id">
      <ElTableColumn prop="employee_name" label="员工" width="110" />
      <ElTableColumn v-if="showProductionLine" label="生产线" width="80">
        <template #default="{ row }">{{ row.production_line ? `${row.production_line}线` : '—' }}</template>
      </ElTableColumn>
      <ElTableColumn prop="craft_name" label="工艺" min-width="110" show-overflow-tooltip />
      <ElTableColumn prop="operation_name" label="工序" min-width="140" show-overflow-tooltip />
      <ElTableColumn prop="display_name" label="名称 / 部位" min-width="180" show-overflow-tooltip />
      <ElTableColumn label="完成次数" width="110" align="right">
        <template #default="{ row }">{{ compactDecimal(row.quantity) }}</template>
      </ElTableColumn>
      <ElTableColumn label="工价" width="100" align="right">
        <template #default="{ row }">{{ compactDecimal(row.unit_price) }}</template>
      </ElTableColumn>
      <ElTableColumn label="金额" width="110" align="right">
        <template #default="{ row }">{{ compactDecimal(row.amount) }}</template>
      </ElTableColumn>
    </ElTable>
  </PagePanel>
</template>
