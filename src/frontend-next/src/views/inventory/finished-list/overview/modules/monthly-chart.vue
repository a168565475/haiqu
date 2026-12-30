<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import type { FinishedOverviewShippedMonth } from '@/types/finishedOverview';

const props = defineProps<{ months: FinishedOverviewShippedMonth[]; currentMonth: string }>();
const peak = computed(() => Math.max(1, ...props.months.map(row => row.quantity)));
</script>

<template>
  <figure class="shipped-chart" aria-label="近十二个月每月出库数量">
    <div
      v-for="row in months"
      :key="row.month"
      class="chart-month"
      :title="`${row.month}&emsp;${formatQuantity(row.quantity)} 件`"
    >
      <i
        :class="{ 'chart-current': row.month === currentMonth }"
        :style="{ height: `${(row.quantity / peak) * 100}px` }"
      ></i>
      <time :datetime="row.month">{{ Number(row.month.slice(5)) }}月</time>
    </div>
  </figure>
</template>

<style scoped lang="scss">
.shipped-chart {
  display: grid;
  height: 128px;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  align-items: end;
  gap: 9px;
}

.chart-month {
  display: flex;
  height: 100%;
  flex-direction: column;
  justify-content: flex-end;
  text-align: center;

  i {
    border-radius: 5px 5px 2px 2px;
    background: var(--erp-color-brand-light-7);
  }

  .chart-current {
    background: var(--erp-color-info);
  }

  time {
    margin-top: 5px;
    color: var(--erp-color-text-muted);
    font-size: 12px;
    white-space: nowrap;
  }
}

@container (width < 440px) {
  .shipped-chart {
    gap: 3px;
  }
}

@container (width < 350px) {
  .shipped-chart {
    height: auto;
    grid-template-columns: repeat(6, minmax(0, 1fr));
    grid-auto-rows: 128px;
  }
}
</style>
