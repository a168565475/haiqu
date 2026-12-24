<script setup lang="ts">
import { OfficeBuilding } from '@element-plus/icons-vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { WarehouseOverview, WarehouseQueue } from '@/types/warehouseWorkbench';
import { countText } from '../../components/todo-item';
import { incoming, outgoing } from '../warehouse-flow';
import FlowLane from './flow-lane.vue';

/** 货从哪来、到哪去，每一处压了几张单 */
defineProps<{ overview: WarehouseOverview }>();
const emit = defineEmits<{ select: [queue: WarehouseQueue] }>();
</script>

<template>
  <PagePanel title="货物进出">
    <div class="flow">
      <div class="lanes" role="group" aria-label="进仓库">
        <FlowLane
          v-for="queue in incoming"
          :key="queue"
          side="in"
          :queue="queue"
          :card="overview.queues[queue]"
          :today="overview.as_of"
          @click="emit('select', queue)"
        />
      </div>
      <div class="hub">
        <OfficeBuilding class="h-32px w-32px" aria-hidden="true" />
        <strong class="text-18px font-600">仓库</strong>
        <dl v-if="overview.today" class="handled">
          <dt>今天已收</dt>
          <dd>{{ countText(overview.today.received) }} 笔</dd>
          <dt>今天已发</dt>
          <dd>{{ countText(overview.today.sent) }} 笔</dd>
        </dl>
      </div>
      <div class="lanes" role="group" aria-label="出仓库">
        <FlowLane
          v-for="queue in outgoing"
          :key="queue"
          side="out"
          :queue="queue"
          :card="overview.queues[queue]"
          :today="overview.as_of"
          @click="emit('select', queue)"
        />
      </div>
    </div>
  </PagePanel>
</template>

<style scoped lang="scss">
.flow {
  --pipe: 48px;

  display: grid;
  gap: var(--pipe);
  grid-template-columns: minmax(0, 1fr) 132px minmax(0, 1fr);
}

.lanes {
  display: grid;
  min-width: 0;
  gap: 10px;
}

.hub {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 16px 12px;
  border-radius: var(--erp-radius-surface);
  color: #fff;
  background: linear-gradient(160deg, var(--erp-color-brand), var(--erp-color-brand-pressed));
}

.handled {
  display: grid;
  gap: 2px 8px;
  margin-top: 6px;
  font-size: 13px;
  grid-template-columns: auto auto;

  dd {
    font-weight: 600;
    text-align: right;
  }
}

@container (max-width: 1080px) {
  .flow {
    --pipe: 28px;

    grid-template-columns: minmax(0, 1fr) 116px minmax(0, 1fr);
  }
}

@container (max-width: 760px) {
  .flow {
    gap: 12px;
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
