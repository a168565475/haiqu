<script setup lang="ts">
import { computed } from 'vue';
import type { PurchaseSpendCurrency } from '@/types/purchaseWorkbench';
import LineChart from '../../components/line-chart.vue';
import { formatSpend, highestMonth, trendMonths } from '../spend';

/** 本年每月已确认采购金额 */
const props = defineProps<{ trend: PurchaseSpendCurrency['trend']; asOf: string; divisor: number; unit: string }>();

const months = computed(() => trendMonths(props.trend, props.asOf, props.divisor));
const points = computed(() =>
  months.value.map(row => ({
    name: `${row.month}月`,
    value: row.value,
    note: row.unpriced_count ? `${row.unpriced_count} 项待计价` : undefined
  }))
);
const highest = computed(() => highestMonth(months.value));
const current = computed(() => months.value.at(-1));
const highestText = computed(() => {
  const row = highest.value;
  return row && row.value !== null ? `${row.month} 月 · ${formatSpend(row.value)} ${props.unit}` : '—';
});
const currentText = computed(() => {
  const row = current.value;
  if (!row || row.value === null) return '待计价';
  return `${row.unpriced_count ? '已计价 ' : ''}${formatSpend(row.value)} ${props.unit}`;
});
</script>

<template>
  <div v-if="current">
    <LineChart :label="`每月采购金额，单位${unit}，截至 ${asOf}`" :unit="unit" :points="points" />
    <dl class="trend-notes mt-8px flex flex-wrap gap-x-32px gap-y-4px border-t-1 border-line border-solid pt-10px">
      <div class="flex gap-8px">
        <dt class="text-secondary">{{ months.some(row => row.unpriced_count) ? '已计价最高月' : '本年最高月' }}</dt>
        <dd class="font-600">{{ highestText }}</dd>
      </div>
      <div class="flex gap-8px">
        <dt class="text-secondary">{{ Number(asOf.slice(5, 7)) }} 月截至 {{ Number(asOf.slice(8)) }} 日</dt>
        <dd class="font-600">{{ currentText }}</dd>
      </div>
    </dl>
  </div>
  <p v-else class="text-secondary">暂无采购走势</p>
</template>
