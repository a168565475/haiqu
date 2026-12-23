<script setup lang="ts">
import TitleCell from '@/components/list/title-cell.vue';
import { money } from '../create-model';
import type { ProductSummary } from '../create-model';

/** 提交前核对：每个产品的数量、金额和要求 */
defineProps<{ rows: ProductSummary[] }>();
</script>

<template>
  <ElTable :data="rows" row-key="key">
    <ElTableColumn label="产品" min-width="200">
      <template #default="{ row }">
        <TitleCell :title="row.name" :note="row.description" />
      </template>
    </ElTableColumn>
    <ElTableColumn label="本次生产量" width="130" align="right">
      <template #default="{ row }">{{ row.quantity }}</template>
    </ElTableColumn>
    <ElTableColumn label="本次金额" width="130" align="right">
      <template #default="{ row }">{{ money(row.amount) }}</template>
    </ElTableColumn>
    <ElTableColumn label="包装要求" min-width="200">
      <template #default="{ row }">
        <span class="whitespace-pre-wrap">{{ row.packaging || '—' }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="生产要求" min-width="200">
      <template #default="{ row }">
        <span class="whitespace-pre-wrap">{{ row.production || '—' }}</span>
      </template>
    </ElTableColumn>
  </ElTable>
</template>
