<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import type { BomChangeRecord } from '@/types/bomChange';
import BomChangeTable from './bom-change-table.vue';

/** BOM 修改记录：一次再确认一行，点开看每一处的改前和改后。没看过的默认展开，都看过就展开最近一次 */
const props = defineProps<{ records: BomChangeRecord[]; showProduct?: boolean }>();

const expanded = computed(() => {
  const unread = props.records.filter(record => record.is_new);
  return (unread.length ? unread : props.records.slice(0, 1)).map(record => record.id);
});
const changesOf = (row: unknown) => (row as BomChangeRecord).changes;
</script>

<template>
  <ElTable :data="records" row-key="id" :expand-row-keys="expanded" data-testid="bom-change-records">
    <ElTableColumn type="expand" width="36">
      <template #default="{ row }">
        <div class="py-10px pl-36px pr-16px"><BomChangeTable :changes="changesOf(row)" /></div>
      </template>
    </ElTableColumn>
    <ElTableColumn label="修改时间" width="160">
      <template #default="{ row }">{{ formatDateTime(row.confirmed_at) }}</template>
    </ElTableColumn>
    <ElTableColumn v-if="showProduct" label="产品" prop="product_name" min-width="140" show-overflow-tooltip />
    <ElTableColumn label="谁改的" width="104" show-overflow-tooltip>
      <template #default="{ row }">{{ row.employee_name || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn label="为什么改" prop="reason" min-width="180" show-overflow-tooltip />
    <ElTableColumn label="改了几处" width="104" align="right">
      <template #default="{ row }">{{ changesOf(row).length }} 处</template>
    </ElTableColumn>
  </ElTable>
</template>
