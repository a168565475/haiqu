<script setup lang="ts">
import { computed } from 'vue';
import type { BomChange } from '@/types/bomChange';

/** 一次改动里的每一处：改前、改后各一格。采购页多一列“已下单” */
const props = defineProps<{ changes: BomChange[] }>();

const kinds: Record<BomChange['kind'], string> = {
  ORDER_QUANTITY: '改数量',
  ADDED: '新增',
  REMOVED: '删除',
  REPLACED: '换料',
  PURCHASE: '要不要买',
  USAGE: '改用量'
};
const kindOf = (row: unknown) => kinds[(row as BomChange).kind];
const hasNote = computed(() => props.changes.some(change => change.note));
</script>

<template>
  <ElTable :data="changes" data-testid="bom-changes">
    <ElTableColumn label="分区" width="88">
      <template #default="{ row }">{{ row.section || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="物料" prop="material" min-width="240" show-overflow-tooltip />
    <ElTableColumn label="改动" width="88">
      <template #default="{ row }">{{ kindOf(row) }}</template>
    </ElTableColumn>
    <ElTableColumn label="改前" prop="before" min-width="130" show-overflow-tooltip />
    <ElTableColumn label="改后" prop="after" min-width="130" show-overflow-tooltip />
    <ElTableColumn v-if="hasNote" label="已下单" min-width="210" show-overflow-tooltip>
      <template #default="{ row }">{{ row.note || '—' }}</template>
    </ElTableColumn>
  </ElTable>
</template>
