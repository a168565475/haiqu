<script setup lang="ts">
import { ref, watch } from 'vue';
import { getWarehouseOverview } from '@/api/warehouseWorkbench';
import { useAuthStore } from '@/stores/auth';
import type { WarehouseDrill, WarehouseOverview } from '@/types/warehouseWorkbench';
import MessagePanel from '../components/message-panel.vue';
import { useRequest } from '../components/use-request';
import WorkbenchFrame from '../components/workbench-frame.vue';
import ActivityPanel from './modules/activity-panel.vue';
import DocumentDialog from './modules/document-dialog.vue';
import PriorityList from './modules/priority-list.vue';
import QueueBoard from './modules/queue-board.vue';

const auth = useAuthStore();
const {
  data: result,
  error,
  retry
} = useRequest([() => auth.identityGeneration], getWarehouseOverview, '加载仓库工作台');
const drill = ref<WarehouseDrill | null>(null);
watch(
  () => auth.identityGeneration,
  () => {
    drill.value = null;
  }
);

function openPriority({ queue, kind, id, task_number: number }: WarehouseOverview['priority'][number]) {
  drill.value = kind === 'task' ? { type: 'items', queue, task: { id, number } } : { type: 'detail', queue, kind, id };
}
</script>

<template>
  <WorkbenchFrame title="仓库工作台" :date="result?.as_of" :loading="!result" :error="error" @retry="retry">
    <template v-if="result">
      <QueueBoard :overview="result" @select="queue => (drill = { type: 'items', queue })" />
      <PriorityList :rows="result.priority" :today="result.as_of" @select="openPriority" />
      <DocumentDialog v-if="drill" :initial="drill" :today="result.as_of" @close="drill = null" />
    </template>
    <template #rail>
      <ActivityPanel @select="drill = $event" />
      <MessagePanel />
    </template>
  </WorkbenchFrame>
</template>
