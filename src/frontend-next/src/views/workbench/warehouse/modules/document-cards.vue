<script setup lang="ts">
import type { WarehouseRow } from '@/types/warehouseWorkbench';
import { rowIdentity } from '@/views/workbench/WarehouseWorkbenchDisplay';

/** 手机上的待办单据：整张卡片都能点 */
const props = defineProps<{ rows: WarehouseRow[]; taskList: boolean }>();
const emit = defineEmits<{ open: [row: WarehouseRow] }>();

const joined = (parts: Array<string | false | null | undefined>) => parts.filter(Boolean).join(' · ');
const noteOf = (row: WarehouseRow) =>
  joined([
    row.number !== rowIdentity(row) && row.number,
    row.date,
    props.taskList ? `${row.document_count} 张领料单` : row.status
  ]);
</script>

<template>
  <div class="grid gap-8px">
    <button
      v-for="row in rows"
      :key="row.kind + row.id"
      type="button"
      class="webview-record"
      @click="emit('open', row)"
    >
      <b class="font-600">{{ rowIdentity(row) }}</b>
      <span>{{ joined([row.product, row.party]) }}</span>
      <small class="text-12px text-secondary">{{ noteOf(row) }}</small>
    </button>
  </div>
</template>

<style scoped>
.webview-record {
  display: grid;
  width: 100%;
  min-height: 44px;
  gap: 4px;
  padding: 12px 14px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  color: inherit;
  background: var(--erp-color-surface);
  overflow-wrap: anywhere;
  text-align: left;
}

.webview-record:active {
  background: var(--erp-color-hover);
}
</style>
