<script setup lang="ts">
import { ref, watch } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { ProductionTaskListItem } from '@/types/productionTask';
import ProductionTaskCostPanel from '../../ProductionTaskCostPanel.vue';
import { useTaskAccess } from '../use-task-access';

const { canViewCost } = useTaskAccess();
const visible = ref(false);
const busy = ref(false);
const task = ref<ProductionTaskListItem | null>(null);

function open(row: ProductionTaskListItem) {
  if (!canViewCost.value) return;
  task.value = row;
  busy.value = false;
  visible.value = true;
}

function beforeClose(done: () => void) {
  if (!busy.value) done();
}

watch(canViewCost, allowed => {
  if (!allowed) visible.value = false;
});

defineExpose({ open });
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    :title="`订单成本 · ${task?.task_number || ''}`"
    :width="1040"
    :min-width="280"
    :close-on-click-modal="false"
    :close-on-press-escape="!busy"
    :show-close="!busy"
    :before-close="beforeClose"
    :minimizable="false"
    destroy-on-close
    @closed="task = null"
  >
    <ProductionTaskCostPanel
      v-if="visible && task && canViewCost"
      :key="task.id"
      :task-id="task.id"
      @busy-change="busy = $event"
    />
  </AppWindowDialog>
</template>
