<script setup lang="ts">
import { computed } from 'vue';
import type { WarehouseQueue, WarehouseRow } from '@/types/warehouseWorkbench';
import { kindLabel, queueLabels, rowIdentity } from '@/views/workbench/WarehouseWorkbenchDisplay';
import HandleLink from './handle-link.vue';

/** 待办单据清单；发料按生产任务列（taskList） */
const props = defineProps<{ rows: WarehouseRow[]; queue: WarehouseQueue; taskList: boolean }>();
const emit = defineEmits<{ open: [row: WarehouseRow] }>();
const labels = computed(() => queueLabels[props.queue]);
</script>

<template>
  <ElTable
    :data="rows"
    :row-key="row => row.kind + row.id"
    row-class-name="open-row"
    max-height="540"
    @row-click="row => emit('open', row)"
  >
    <ElTableColumn label="生产任务单号" min-width="140">
      <template #default="{ row }">
        <span class="font-500">{{ row.task_number || '—' }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="产品" min-width="150">
      <template #default="{ row }">{{ row.product || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn v-if="!taskList" :label="labels.number" min-width="150">
      <template #default="{ row }">
        {{ row.number || '—' }}
        <small v-if="kindLabel(row)" class="block text-12px text-secondary">{{ kindLabel(row) }}</small>
      </template>
    </ElTableColumn>
    <ElTableColumn :label="labels.party" min-width="130">
      <template #default="{ row }">{{ row.party || '—' }}</template>
    </ElTableColumn>
    <ElTableColumn :label="taskList ? '最早提交' : labels.date" width="112">
      <template #default="{ row }">{{ row.date ?? '未设置' }}</template>
    </ElTableColumn>
    <ElTableColumn :label="taskList ? '待审核领料单' : '单据状态'" min-width="116">
      <template #default="{ row }">{{ taskList ? `${row.document_count} 张` : row.status }}</template>
    </ElTableColumn>
    <ElTableColumn label="操作" width="136" fixed="right">
      <template #default="{ row }">
        <ElButton
          class="row-link"
          link
          type="primary"
          :aria-label="`查看${rowIdentity(row)}`"
          @click.stop="emit('open', row)"
        >
          查看
        </ElButton>
        <HandleLink class="ml-12px" text :queue="queue" :row="row" />
      </template>
    </ElTableColumn>
  </ElTable>
</template>

<style scoped>
:deep(.open-row) {
  cursor: pointer;
}
</style>
