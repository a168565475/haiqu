<script setup lang="ts">
import type { BomPurchaseResult } from '@/types/bomPurchasing';

/** 采购实际和 BOM 不一样的行，只读 */
defineProps<{ rows: BomPurchaseResult[] }>();
</script>

<template>
  <ElTable :data="rows" row-key="bom_line_id" data-testid="purchase-results">
    <ElTableColumn label="分区" prop="section" width="100" />
    <ElTableColumn label="物料" prop="name" min-width="140" show-overflow-tooltip />
    <ElTableColumn label="规格" min-width="120" show-overflow-tooltip>
      <template #default="{ row }">{{ row.specification || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="颜色" min-width="100" show-overflow-tooltip>
      <template #default="{ row }">{{ row.color || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="BOM 要" width="120" align="right">
      <template #default="{ row }">{{ row.required || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="实际" width="120" align="right">
      <template #default="{ row }">{{ row.ordered || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="说明" prop="result" min-width="240" show-overflow-tooltip />
  </ElTable>
</template>
