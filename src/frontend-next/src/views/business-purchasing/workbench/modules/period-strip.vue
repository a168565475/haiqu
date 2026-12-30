<script setup lang="ts">
import { formatQuantity } from '@/utils/format';
import { shortDay } from '@/views/workbench/components/workbench-text';
import type { Period, PeriodKey } from '../overview';
import { wan } from '../overview';

/** 五个时间段并排，选中的那格放大；下面的日子轴跟着亮到那天 */
defineProps<{ periods: Period[] }>();
const chosen = defineModel<PeriodKey>({ required: true });
</script>

<template>
  <div class="periods" role="group" aria-label="看哪段时间">
    <button
      v-for="row in periods"
      :key="row.key"
      type="button"
      :class="{ 'is-late': row.key === 'late' && row.orders, 'is-empty': !row.orders && !row.bills }"
      :aria-pressed="chosen === row.key"
      @click="chosen = row.key"
    >
      <span class="name">
        {{ row.label }}
        {{ row.key === 'late' ? '没出' : '要出' }}
        <small v-if="row.until && row.key !== 'late'">到 {{ shortDay(row.until) }}</small>
      </span>
      <span class="main">
        <small>数量</small>
        <b>{{ formatQuantity(row.quantity) }}</b>
        <small>{{ row.orders }} 张</small>
      </span>
      <span class="money">
        <span>
          <small>货款</small>
          {{ wan(row.goods) }}
        </span>
        <span>
          <small>要付</small>
          {{ wan(row.bills) }}
        </span>
      </span>
    </button>
  </div>
</template>

<style scoped lang="scss">
.periods {
  display: flex;
  border-bottom: 1px solid var(--erp-color-border);
}

button {
  display: grid;
  min-width: 0;
  flex: 1 1 0;
  align-content: center;
  gap: 6px;
  min-height: 128px;
  padding: 14px 20px;
  border-radius: 0;
  background: transparent;
  color: var(--erp-color-text-primary);
  cursor: pointer;
  text-align: left;
  transition: flex-grow 0.2s ease;

  + button {
    border-left: 1px solid var(--erp-color-border);
  }

  &:hover {
    background: var(--erp-color-hover);
  }

  &:focus-visible {
    outline-offset: -2px;
  }

  &[aria-pressed='true'] {
    flex-grow: 1.7;
    background: var(--erp-color-selected);
  }
}

small {
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  font-weight: 400;
}

.name {
  font-weight: 600;
  line-height: 20px;

  small {
    margin-left: 4px;
  }
}

.main {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0 8px;

  b {
    font-size: 22px;
    font-variant-numeric: tabular-nums;
    font-weight: 600;
    line-height: 32px;
  }
}

.money {
  display: flex;
  flex-wrap: wrap;
  gap: 0 16px;
  font-variant-numeric: tabular-nums;
  font-weight: 600;
  line-height: 20px;
}

[aria-pressed='true'] {
  .name {
    font-size: 16px;
  }

  .main b {
    font-size: 36px;
    line-height: 44px;
  }

  .money {
    font-size: 18px;
    line-height: 26px;
  }
}

.is-late :is(.name, b) {
  color: var(--erp-color-danger);
}

.is-empty :is(b, .money) {
  color: var(--erp-color-text-muted);
  font-weight: 400;
}

@container (max-width: 860px) {
  .periods {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (prefers-reduced-motion: reduce) {
  button {
    transition: none;
  }
}
</style>
