<script setup lang="ts">
import { formatQuantity } from '@/utils/format';
import type { FinishedPeriodKey } from '@/types/finishedOverview';
import type { PeriodTile } from '../use-finished-overview';

defineProps<{ periods: PeriodTile[] }>();
const chosen = defineModel<FinishedPeriodKey>({ required: true });

function move(event: KeyboardEvent, step: number) {
  const buttons = [...(event.currentTarget as HTMLElement).querySelectorAll('button')];
  const index = buttons.indexOf(event.target as HTMLButtonElement);
  buttons[(index + step + buttons.length) % buttons.length]?.focus();
}
</script>

<template>
  <div
    class="periods"
    role="group"
    aria-label="按出货日期看"
    @keydown.left.prevent="move($event, -1)"
    @keydown.right.prevent="move($event, 1)"
  >
    <button
      v-for="row in periods"
      :key="row.key"
      type="button"
      :aria-pressed="chosen === row.key"
      @click="chosen = row.key"
    >
      <span class="period-name">
        <b>{{ row.label }}</b>
        <span>{{ formatQuantity(row.orders) }} 张</span>
        <small v-if="row.until">{{ row.until }}</small>
        <small v-else-if="row.key === 'late' && row.orders">
          {{ row.shortOrders ? `还差货 ${formatQuantity(row.shortOrders)} 张` : '货够了' }}
        </small>
      </span>
      <span class="numbers">
        <span class="need">{{ formatQuantity(row.need) }} 件</span>
        <span>能出 {{ formatQuantity(row.ready) }}</span>
        <span>差 {{ formatQuantity(row.short) }}</span>
      </span>
    </button>
  </div>
</template>

<style scoped lang="scss">
.periods {
  display: grid;
  grid-template-columns: 1.25fr 1fr 1fr 0.9fr 1fr;
  gap: clamp(12px, 2cqi, 40px);
  padding: 0 var(--gutter);
  border: 1px solid var(--erp-color-border);
  background: var(--erp-color-subtle);
}

button {
  position: relative;
  display: grid;
  min-width: 0;
  align-content: start;
  gap: 3px;
  padding: 10px 0 12px;
  color: var(--erp-color-text-secondary);
  font-variant-numeric: tabular-nums;
  text-align: left;

  &:hover,
  &[aria-pressed='true'] .period-name {
    color: var(--erp-color-selected-text);
  }

  &:hover b {
    text-decoration: underline;
    text-underline-offset: 3px;
  }

  &[aria-pressed='true']::after {
    position: absolute;
    right: 0;
    bottom: 0;
    left: 0;
    height: 3px;
    border-radius: 3px 3px 0 0;
    background: var(--erp-color-brand);
    content: '';
  }
}

.period-name,
.numbers {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0 8px;
  white-space: nowrap;
}

.period-name {
  color: var(--erp-color-text-primary);
  font-size: 14px;
  line-height: 22px;
}

small,
.numbers {
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 18px;
}

.need {
  color: var(--erp-color-text-primary);
  font-weight: 500;
}

@container (max-width: 1180px) {
  .period-name {
    column-gap: 6px;
    font-size: 13px;
  }

  .need {
    width: 100%;
  }
}

@container (max-width: 760px) {
  .periods {
    grid-template-columns: repeat(auto-fit, minmax(min(148px, 100%), 1fr));
    row-gap: 0;
  }
}
</style>
