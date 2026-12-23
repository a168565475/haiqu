<script setup lang="ts">
import type { ProductionDashboardReport } from '@/types/productionDashboard';
import { quantity, shortDate } from '../presentation';
import SafeLink from './safe-link.vue';

/** 当日报工单 */
defineProps<{ items: ProductionDashboardReport[] }>();
const linesOf = (item: ProductionDashboardReport) =>
  item.lines.map(line => `${line.operation} ${quantity(line.quantity)} ${line.unit}`);
</script>

<template>
  <ElTable :data="items" row-key="id" max-height="300">
    <ElTableColumn label="报工单号" min-width="116">
      <template #default="{ row }"><SafeLink :href="row.href" :text="row.number" /></template>
    </ElTableColumn>
    <ElTableColumn prop="task_number" label="生产任务单号" min-width="116" />
    <ElTableColumn prop="workshop_name" label="车间" min-width="84" />
    <ElTableColumn label="生产日期" width="84">
      <template #default="{ row }">{{ shortDate(row.production_date) }}</template>
    </ElTableColumn>
    <ElTableColumn label="报工内容" min-width="120">
      <template #default="{ row }">
        <span v-for="(text, index) in linesOf(row)" :key="index" class="block">{{ text }}</span>
      </template>
    </ElTableColumn>
  </ElTable>
</template>
