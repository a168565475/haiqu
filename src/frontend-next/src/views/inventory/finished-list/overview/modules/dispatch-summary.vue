<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import type { FinishedOverviewStock } from '@/types/finishedOverview';
import type { OrderGroups } from '../board';

const props = defineProps<{ groups: OrderGroups; stock: FinishedOverviewStock }>();

const tiles = computed(() => {
  const { ready, week, late } = props.groups;
  const { old, total } = props.stock;
  const share = total ? Math.round((old / total) * 100) : 0;
  return [
    { label: '现在能出', quantity: ready.reduce((sum, row) => sum + row.ready, 0), hint: `${ready.length} 张` },
    { label: '这周没货', quantity: week.reduce((sum, row) => sum + row.need, 0), hint: `${week.length} 张` },
    { label: '过期没货', quantity: late.reduce((sum, row) => sum + row.need, 0), hint: `${late.length} 张` },
    { label: '放了 3 个月以上', quantity: old, hint: `占库存 ${share}%` }
  ];
});
</script>

<template>
  <section class="board-summary" aria-label="成品概况" aria-live="polite">
    <div v-for="tile in tiles" :key="tile.label" class="summary-tile">
      <span class="summary-label">{{ tile.label }}</span>
      <div class="summary-value">
        <b>{{ formatQuantity(tile.quantity) }}</b>
        <span>{{ tile.hint }}</span>
      </div>
    </div>
  </section>
</template>

<style scoped lang="scss">
.board-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 16px;
}

.summary-tile {
  padding: 16px 18px;
  border: 1px solid var(--erp-color-border);
  border-radius: 14px;
  background: var(--erp-color-surface);
}

.summary-label {
  padding: 3px 9px;
  border-radius: 6px;
  background: var(--erp-color-disabled);
  color: var(--erp-color-neutral);
  font-size: 13px;
  font-weight: 600;

  .summary-tile:first-child & {
    background: var(--erp-color-success-soft);
    color: var(--erp-color-success);
  }

  .summary-tile:nth-child(2) & {
    background: var(--erp-color-warning-soft);
    color: var(--erp-color-warning);
  }

  .summary-tile:nth-child(3) & {
    background: var(--erp-color-danger-soft);
    color: var(--erp-color-danger);
  }
}

.summary-value {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  column-gap: 6px;
  margin-top: 10px;

  b {
    font-size: 30px;
    line-height: 1.2;
    letter-spacing: -0.01em;
  }

  span {
    color: var(--erp-color-text-muted);
  }
}

@container (width < 1000px) {
  .board-summary {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@container (width < 680px) {
  .board-summary {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
