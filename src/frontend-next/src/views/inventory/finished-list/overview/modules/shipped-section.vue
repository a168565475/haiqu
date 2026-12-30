<script setup lang="ts">
import { formatDate, formatQuantity } from '@/utils/format';
import type { FinishedOverviewShipped } from '@/types/finishedOverview';
import MonthlyChart from './monthly-chart.vue';
import OverviewList from './overview-list.vue';

defineProps<{ shipped: FinishedOverviewShipped }>();
const emit = defineEmits<{ openOutbound: [id: string] }>();
</script>

<template>
  <section class="shipped" aria-label="已出库">
    <header>
      <h2>已出库</h2>
      <span>
        今天
        <b>{{ formatQuantity(shipped.today) }}</b>
      </span>
      <span>
        这周
        <b>{{ formatQuantity(shipped.week) }}</b>
      </span>
      <span>
        这个月
        <b>{{ formatQuantity(shipped.month) }}</b>
      </span>
    </header>
    <MonthlyChart v-if="shipped.months.length" :months="shipped.months" />
    <p v-else class="py-16px text-center text-secondary">暂无出库记录</p>

    <div class="records">
      <OverviewList v-slot="{ visible }" title="出了一部分的" :rows="shipped.partial" empty="没有出了一部分的单">
        <div class="partial headings">
          <span>单号</span>
          <span>品名</span>
          <span>订了</span>
          <span>已出</span>
          <span>在库</span>
          <span>还差</span>
        </div>
        <ul>
          <li v-for="row in visible" :key="row.key" class="partial record">
            <b>{{ row.number }}</b>
            <span>{{ row.products || '—' }}</span>
            <span>{{ formatQuantity(row.ordered) }}</span>
            <span>{{ formatQuantity(row.shipped) }}</span>
            <span>{{ formatQuantity(row.stock) }}</span>
            <span :class="{ shortage: row.short > 0 }">{{ formatQuantity(row.short) }}</span>
          </li>
        </ul>
      </OverviewList>

      <OverviewList v-slot="{ visible }" title="最近出库" :rows="shipped.recent" empty="最近没有出库记录">
        <div class="recent headings">
          <span>日期</span>
          <span>单号</span>
          <span>品名</span>
          <span>数量</span>
        </div>
        <ul>
          <li v-for="row in visible" :key="row.id">
            <button
              class="recent record"
              type="button"
              :title="[row.number, row.by].filter(Boolean).join(' ')"
              @click="emit('openOutbound', row.id)"
            >
              <span>{{ formatDate(row.date) }}</span>
              <b>{{ row.order || row.number }}</b>
              <span>{{ row.products || '—' }}</span>
              <b>{{ formatQuantity(row.quantity) }}</b>
            </button>
          </li>
        </ul>
      </OverviewList>
    </div>
  </section>
</template>

<style scoped lang="scss">
.shipped {
  margin: 14px 0;
  padding: 16px var(--gutter);
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}

header {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px 28px;

  span {
    color: var(--erp-color-text-secondary);
    font-size: 14px;
  }

  b {
    margin-left: 6px;
    color: var(--erp-color-text-primary);
    font-size: 20px;
    line-height: 28px;
  }
}

b,
h2 {
  font-weight: 600;
}

h2 {
  font-size: 17px;
}

.records {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
  gap: 12px 4cqi;
}

.headings {
  min-height: 30px;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
}

.record {
  min-height: 38px;
  padding: 6px 0;
  border-top: 1px solid var(--erp-color-border-subtle);
}

.partial,
.recent {
  display: grid;
  align-items: center;
  gap: 12px;
  overflow-wrap: anywhere;
}

.partial {
  grid-template-columns: 80px minmax(0, 1fr) repeat(4, minmax(62px, 0.36fr));

  > :nth-child(n + 3) {
    text-align: right;
  }
}

.shortage {
  color: var(--erp-color-warning);
  font-weight: 600;
}

.recent {
  grid-template-columns: 96px minmax(96px, 1fr) minmax(0, 2fr) 74px;
  width: 100%;
  font-variant-numeric: tabular-nums;
  text-align: left;

  > :last-child {
    text-align: right;
  }
}

button.recent {
  b:first-of-type {
    color: var(--erp-color-selected-text);
  }

  &:hover {
    background: var(--erp-color-hover);
  }

  &:hover b:first-of-type {
    text-decoration: underline;
  }
}

@container (max-width: 1140px) {
  .records {
    grid-template-columns: minmax(0, 1fr);
  }
}

@container (max-width: 570px) {
  .partial,
  .recent {
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 4px;
    font-size: 12px;
  }

  .partial > :nth-child(-n + 2) {
    grid-column: span 2;
  }
}
</style>
