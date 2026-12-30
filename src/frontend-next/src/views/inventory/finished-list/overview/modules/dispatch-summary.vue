<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import type { FinishedOverviewStock } from '@/types/finishedOverview';
import { columnLabels } from '../board';
import type { OrderGroups } from '../board';

const props = defineProps<{ groups: OrderGroups; stock: FinishedOverviewStock }>();

const tiles = computed(() => {
  const { ready, week, late } = props.groups;
  const { old, total } = props.stock;
  const share = total ? Math.round((old / total) * 100) : 0;
  return [
    {
      label: columnLabels.ready,
      quantity: ready.reduce((sum, row) => sum + row.ready, 0),
      hint: `共 ${formatQuantity(ready.length)} 单`
    },
    {
      label: columnLabels.week,
      quantity: week.reduce((sum, row) => sum + row.need, 0),
      hint: `共 ${formatQuantity(week.length)} 单`
    },
    {
      label: columnLabels.late,
      quantity: late.reduce((sum, row) => sum + row.need, 0),
      hint: `共 ${formatQuantity(late.length)} 单`
    },
    { label: '放了 3 个月以上', quantity: old, hint: `占库存 ${share}%` }
  ];
});
</script>

<template>
  <section class="board-summary" aria-label="成品概况" aria-live="polite">
    <div v-for="tile in tiles" :key="tile.label" class="summary-tile">
      <span class="summary-label">{{ tile.label }}</span>
      <div class="summary-value">
        <div class="summary-quantity">
          <b>{{ formatQuantity(tile.quantity) }}</b>
          <span>件</span>
        </div>
        <span class="summary-hint">{{ tile.hint }}</span>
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
  align-items: baseline;
  column-gap: 6px;
  margin-top: 10px;
  white-space: nowrap;
}

.summary-quantity {
  container-type: inline-size;
  display: flex;
  min-width: 0;
  flex: 1;
  align-items: baseline;
  gap: 4px;

  b {
    /* 给“件”和间距留出 18px，剩余宽度容纳七位数和两个千分位逗号。 */
    font-size: min(30px, calc((100cqi - 18px) / 4.8));
    line-height: 36px;
    letter-spacing: -0.01em;
  }

  span {
    flex: 0 0 1em;
    color: var(--erp-color-text-secondary);
  }
}

.summary-hint {
  color: var(--erp-color-text-muted);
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
