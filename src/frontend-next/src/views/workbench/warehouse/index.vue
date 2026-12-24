<script setup lang="ts">
import { computed, onDeactivated, ref, watch } from 'vue';
import { getWarehouseOverview } from '@/api/warehouseWorkbench';
import { onPageReturn } from '@/composables/usePageActive';
import { useAuthStore } from '@/stores/auth';
import type { WarehouseDrill, WarehouseOverview } from '@/types/warehouseWorkbench';
import MessagePanel from '../components/message-panel.vue';
import { useRequest } from '../components/use-request';
import WorkbenchFrame from '../components/workbench-frame.vue';
import ActivityPanel from './modules/activity-panel.vue';
import DocumentDialog from './modules/document-dialog.vue';
import FlowBoard from './modules/flow-board.vue';
import PriorityList from './modules/priority-list.vue';
import { firstToHandle, summarize } from './warehouse-flow';

const auth = useAuthStore();
const {
  data: result,
  error,
  retry,
  refresh
} = useRequest([() => auth.identityGeneration], getWarehouseOverview, '加载仓库工作台');
const drill = ref<WarehouseDrill | null>(null);
watch(
  () => auth.identityGeneration,
  () => {
    drill.value = null;
  }
);
// 去办完单据再回来：数字要是新的，打开过的清单已经过时
onPageReturn(refresh);
onDeactivated(() => {
  drill.value = null;
});
const summary = computed(() => result.value && summarize(result.value));

function openPriority({ queue, kind, id, task_number: number }: WarehouseOverview['priority'][number]) {
  drill.value = kind === 'task' ? { type: 'items', queue, task: { id, number } } : { type: 'detail', queue, kind, id };
}
</script>

<template>
  <WorkbenchFrame title="仓库工作台" :date="result?.as_of" :loading="!result" :error="error" @retry="retry">
    <template #heading>
      <p v-if="summary && summary.total !== null" class="headline text-15px">
        <template v-if="summary.total">
          有
          <b class="font-600">{{ summary.total }}</b>
          件要办
          <span v-if="summary.late" class="text-danger">，{{ summary.late }} 件已过约定日期</span>
        </template>
        <template v-else>手上没有要办的单</template>
      </p>
    </template>
    <template v-if="result">
      <FlowBoard :overview="result" @select="queue => (drill = { type: 'items', queue })" />
      <PriorityList :rows="firstToHandle(result)" :today="result.as_of" @select="openPriority" />
      <DocumentDialog v-if="drill" :initial="drill" :today="result.as_of" @close="drill = null" />
    </template>
    <template #rail>
      <ActivityPanel @select="drill = $event" />
      <MessagePanel />
    </template>
  </WorkbenchFrame>
</template>
