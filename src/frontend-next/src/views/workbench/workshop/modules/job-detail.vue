<script setup lang="ts">
import { computed } from 'vue';
import type { DirectorDetail, DirectorWorkshop } from '@/types/workshopDirectorWorkbench';
import { amount, countdown, deadlineLabel, orderAmounts, stageLabel } from '@/views/workbench/WorkshopDirectorDisplay';
import { dueClass } from '../due-class';
import RecordTable from './record-table.vue';

/** 一项作业计划：期限、数量、工序进度和报工（入库）记录 */
const props = defineProps<{ detail: DirectorDetail; workshop: DirectorWorkshop }>();
const job = computed(() => props.detail.job);
const assembly = computed(() => props.workshop === 'ASSEMBLY');
const facts = computed(() => {
  const { quantity, progress_percent: progress, craft_name: craft } = job.value;
  const rows = [{ label: '排产单', value: job.value.schedule_number }];
  if (craft) rows.push({ label: '工艺', value: craft });
  rows.push({ label: '订单数量', value: orderAmounts(job.value) || '—' });
  if (progress !== null) rows.push({ label: '完成进度', value: `${progress}%` });
  if (quantity.target !== null || quantity.done !== null) {
    rows.push(
      { label: assembly.value ? '产品需求' : '该工序要求', value: amount(quantity.target, quantity.unit) },
      { label: assembly.value ? '累计成品入库' : '该工序已报', value: amount(quantity.done, quantity.unit) },
      { label: '还差', value: amount(quantity.remaining, quantity.unit) }
    );
  }
  return rows;
});
const sections = computed(() => {
  const rows = [{ title: '报工记录', records: props.detail.reports, name: '报工记录' }];
  if (assembly.value) rows.push({ title: '成品入库记录', records: props.detail.receipts, name: '成品入库记录' });
  return rows;
});
</script>

<template>
  <header class="flex flex-wrap items-baseline gap-x-12px gap-y-2px">
    <strong class="text-16px font-600">{{ job.task_number }}</strong>
    <span>{{ job.product_name }}</span>
    <span class="text-secondary">{{ stageLabel[job.stage] }}</span>
    <span class="ml-auto">
      {{ deadlineLabel[workshop] }}
      <b class="font-600">{{ job.due_date }}</b>
      <b v-if="job.stage !== 'completed'" class="ml-8px font-600" :class="dueClass(job.days_remaining)">
        {{ countdown(job.days_remaining) }}
      </b>
    </span>
  </header>
  <dl class="facts mt-12px">
    <div v-for="fact in facts" :key="fact.label">
      <dt class="text-12px text-secondary">{{ fact.label }}</dt>
      <dd class="break-words font-500">{{ fact.value }}</dd>
    </div>
  </dl>
  <p v-if="job.quantity.reason" class="mt-8px text-secondary">{{ job.quantity.reason }}</p>

  <template v-if="detail.operations.length">
    <h4 class="section-title">工序进度</h4>
    <ElTable :data="detail.operations">
      <ElTableColumn label="工序" min-width="180">
        <template #default="{ row }">
          {{ row.name }}
          <small v-if="row.reason" class="block text-12px text-secondary">{{ row.reason }}</small>
        </template>
      </ElTableColumn>
      <ElTableColumn label="要求" min-width="100" align="right">
        <template #default="{ row }">{{ amount(row.target, row.unit) }}</template>
      </ElTableColumn>
      <ElTableColumn label="已报工" min-width="100" align="right">
        <template #default="{ row }">{{ amount(row.done, row.unit) }}</template>
      </ElTableColumn>
      <ElTableColumn label="还差" min-width="100" align="right">
        <template #default="{ row }">{{ amount(row.remaining, row.unit) }}</template>
      </ElTableColumn>
    </ElTable>
  </template>

  <template v-for="section in sections" :key="section.title">
    <h4 class="section-title">{{ section.title }}</h4>
    <p v-if="section.records === null" class="text-secondary">当前账号没有查看{{ section.name }}的权限。</p>
    <p v-else-if="!section.records.length" class="text-secondary">暂无{{ section.name }}。</p>
    <RecordTable v-else :records="section.records" />
  </template>
</template>

<style scoped>
.facts {
  display: grid;
  gap: 12px 24px;
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
}

.section-title {
  margin: 16px 0 8px;
  font-weight: 600;
}
</style>
