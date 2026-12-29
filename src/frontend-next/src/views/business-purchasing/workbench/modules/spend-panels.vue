<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { formatAmount } from '@/utils/format';
import type { BizWorkbench } from '@/types/businessPurchasing';
import PagePanel from '@/components/page/page-panel.vue';
import LineChart from '@/views/workbench/components/line-chart.vue';
import RankList from '@/views/workbench/components/rank-list.vue';

/** 每月签了多少钱的合同，今年向谁买得多 */
const props = defineProps<{ summary: BizWorkbench }>();
const router = useRouter();
const points = computed(() =>
  props.summary.months.map(row => ({
    name: `${Number(row.month.slice(5))}月`,
    value: Number(row.amount) / 10_000,
    note: row.month
  }))
);
const suppliers = computed(() => {
  const most = Number(props.summary.suppliers[0]?.amount ?? 0);
  return props.summary.suppliers.map(row => ({
    key: row.supplier,
    name: row.name,
    note: `${row.orders} 张`,
    value: formatAmount(row.amount, ''),
    percent: most ? (Number(row.amount) / most) * 100 : 0
  }));
});
const openSupplier = (supplier: string) => router.push({ name: 'biz-orders', query: { supplier } });
</script>

<template>
  <div class="spend">
    <PagePanel title="每月签约金额">
      <LineChart label="近十二个月每月签约金额，单位万元" unit="万元" :points="points" />
    </PagePanel>
    <PagePanel :title="`${summary.as_of.slice(0, 4)} 年供应商`">
      <RankList v-if="suppliers.length" :items="suppliers" clickable @select="openSupplier" />
      <p v-else class="text-secondary">今年还没有签过合同</p>
    </PagePanel>
  </div>
</template>

<style scoped>
.spend {
  display: grid;
  gap: 12px;
  grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
}

@container (max-width: 900px) {
  .spend {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
