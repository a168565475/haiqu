<script setup lang="ts">
import { computed } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { WarehouseOverview, WarehouseQueue } from '@/types/warehouseWorkbench';
import { queueLabels, queueSubtitle, rowIdentity } from '@/views/workbench/WarehouseWorkbenchDisplay';

/** 五类仓库待办，每类下面带出排在最前的一张单 */
const props = defineProps<{ overview: WarehouseOverview }>();
const emit = defineEmits<{ select: [queue: WarehouseQueue] }>();

const groups: Array<{ title: string; queues: WarehouseQueue[] }> = [
  { title: '入库与生产发料', queues: ['inbound', 'purchase', 'issue'] },
  { title: '外发收发', queues: ['dispatch', 'returns'] }
];

function previewNote(queue: WarehouseQueue) {
  const { preview } = props.overview.queues[queue];
  if (!preview) return '';
  const documents =
    queue === 'issue' && preview.document_count !== undefined ? `有 ${preview.document_count} 张领料单` : preview.party;
  return [preview.product, documents].filter(Boolean).join(' · ');
}

const board = computed(() =>
  groups.map(group => ({
    title: group.title,
    cards: group.queues.map(queue => {
      const card = props.overview.queues[queue];
      return {
        queue,
        card,
        title: queueLabels[queue].title,
        unit: queue === 'issue' ? '个任务' : '张',
        subtitle: queueSubtitle(queue, card),
        late: queue === 'returns' && (card.breakdown.overdue ?? 0) > 0,
        preview: card.preview ? rowIdentity(card.preview) : '',
        note: previewNote(queue)
      };
    })
  }))
);
</script>

<template>
  <div class="queue-board">
    <PagePanel v-for="group in board" :key="group.title" :title="group.title" flush>
      <div class="queues" :style="{ '--columns': group.cards.length }">
        <button
          v-for="item in group.cards"
          :key="item.queue"
          type="button"
          class="queue-card"
          :data-queue="item.queue"
          :disabled="!item.card.available"
          @click="emit('select', item.queue)"
        >
          <span class="queue-title font-500">{{ item.title }}</span>
          <span class="figure">
            {{ item.card.count ?? '—' }}
            <small>{{ item.unit }}</small>
          </span>
          <span class="text-12px" :class="item.late ? 'text-danger' : 'text-secondary'">{{ item.subtitle }}</span>
          <span class="preview">
            <template v-if="item.preview">
              <b class="font-500">{{ item.preview }}</b>
              <small class="block text-12px text-secondary">{{ item.note }}</small>
            </template>
            <span v-else class="text-12px text-secondary">
              {{ item.card.available ? '暂无待办单据' : '单据不可见' }}
            </span>
          </span>
        </button>
      </div>
    </PagePanel>
  </div>
</template>

<style scoped lang="scss">
.queue-board {
  display: grid;
  gap: 12px;
  grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
}

.queues {
  display: grid;
  height: 100%;
  overflow: hidden;
  grid-template-columns: repeat(var(--columns), minmax(0, 1fr));
}

.queue-card {
  display: grid;
  align-content: start;
  gap: 2px;
  margin-left: -1px;
  padding: 12px 16px;
  border-left: 1px solid var(--erp-color-border);
  color: inherit;
  background: transparent;
  text-align: left;
  cursor: pointer;

  &:hover:not(:disabled) {
    background: var(--erp-color-hover);
  }

  &:focus-visible {
    outline-offset: -2px;
  }

  &:disabled {
    cursor: default;
  }
}

.figure {
  font-size: 26px;
  font-weight: 600;
  line-height: 34px;

  small {
    color: var(--erp-color-text-secondary);
    font-size: 12px;
    font-weight: 400;
  }
}

.preview {
  min-width: 0;
  margin-top: 6px;
  padding-top: 8px;
  border-top: 1px solid var(--erp-color-border);
  overflow-wrap: anywhere;
}

@container (max-width: 900px) {
  .queue-board {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
