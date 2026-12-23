<script setup lang="ts">
import type { ProductionDashboardReceipt } from '@/types/productionDashboard';
import { quantity, shortDate } from '../presentation';
import SafeLink from './safe-link.vue';

/** 当日成品入库单 */
defineProps<{ items: ProductionDashboardReceipt[] }>();
</script>

<template>
  <ElTable :data="items" row-key="id" max-height="300">
    <ElTableColumn label="入库单号" min-width="116">
      <template #default="{ row }"><SafeLink :href="row.href" :text="row.number" /></template>
    </ElTableColumn>
    <ElTableColumn prop="name" label="产品" min-width="120" show-overflow-tooltip />
    <ElTableColumn label="业务日期" width="84">
      <template #default="{ row }">{{ shortDate(row.date) }}</template>
    </ElTableColumn>
    <ElTableColumn label="入库数量" min-width="90" align="right">
      <template #default="{ row }">{{ quantity(row.quantity) }} {{ row.unit }}</template>
    </ElTableColumn>
  </ElTable>
</template>
