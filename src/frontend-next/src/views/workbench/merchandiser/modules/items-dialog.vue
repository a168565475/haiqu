<script setup lang="ts">
import { computed, ref } from 'vue';
import { getMerchandiserItems } from '@/api/merchandiserWorkbench';
import type { MerchandiserSelection } from '@/types/merchandiserWorkbench';
import DialogShell from '../../components/items-dialog.vue';
import { useRequest } from '../../components/use-request';

/** 跟单明细：列由接口按类别给出，单号进生产任务 */
const props = defineProps<{ selection: MerchandiserSelection }>();
const emit = defineEmits<{ close: [] }>();
const page = ref(1);
const {
  data: result,
  error,
  retry
} = useRequest(
  [() => props.selection, page],
  signal => getMerchandiserItems(props.selection, page.value, signal),
  '加载跟单明细'
);
const rows = computed(() => result.value?.data.rows ?? []);
</script>

<template>
  <DialogShell
    v-model:page="page"
    :title="selection.title"
    :width="1120"
    :loading="!result"
    :error="error"
    :empty-text="rows.length ? '' : '当前没有符合条件的记录。'"
    :total="result?.meta.total ?? 0"
    :unit="selection.unit"
    :page-size="result?.meta.page_size ?? 20"
    @retry="retry"
    @close="emit('close')"
  >
    <ElTable :data="rows" max-height="540">
      <ElTableColumn label="生产任务单号" min-width="136" fixed="left">
        <template #default="{ row }">
          <RouterLink class="item-link" :to="{ name: 'production-task-detail', params: { taskId: row.task_id } }">
            {{ row.task_number }}
          </RouterLink>
        </template>
      </ElTableColumn>
      <ElTableColumn v-for="column in result?.data.columns" :key="column.key" :label="column.label" min-width="110">
        <template #default="{ row }">{{ row.cells[column.key] || '—' }}</template>
      </ElTableColumn>
    </ElTable>
  </DialogShell>
</template>

<style scoped>
.item-link {
  color: var(--erp-color-selected-text);
  font-weight: 500;
}

.item-link:hover {
  text-decoration: underline;
}
</style>
