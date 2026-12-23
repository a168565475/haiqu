<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { PurchaseSpendSupplier, SpendPeriod } from '@/types/purchaseWorkbench';
import OptionSwitch from '../../components/option-switch.vue';
import RankList from '../../components/rank-list.vue';
import SectionState from '../../components/section-state.vue';
import StatTile from '../../components/stat-tile.vue';
import { dayRange } from '../../components/workbench-text';
import { currencyName } from '../spend';
import { spendPeriods, useSpend } from '../use-spend';
import SpendTrend from './spend-trend.vue';

/** 采购额：三段合计、供应商排名和本年走势 */
const props = defineProps<{ asOf: string }>();
const { reports, failed, retry, currencies, currency, values, divisor, unit, formatMoney, statusOf, stateLabel } =
  useSpend(() => props.asOf);

const TOP = 5;
const active = ref<SpendPeriod>('month');
const expanded = ref(false);
watch([active, currency], () => {
  expanded.value = false;
});

const range = (period: SpendPeriod) => {
  const report = reports.value[period];
  return report ? dayRange(report.start_date, report.end_date) : '';
};
const periodMoney = (period: SpendPeriod) =>
  reports.value[period] && !statusOf(period) ? formatMoney(values.value[period]?.amount ?? 0) : '—';
const periodTitle = (period: SpendPeriod) => {
  const group = values.value[period];
  return group && !statusOf(period) ? `${group.amount} ${currency.value}` : undefined;
};

const current = computed(() => values.value[active.value]);
const suppliers = computed(() => current.value?.suppliers ?? []);
const largest = computed(() => Number(suppliers.value[0]?.amount ?? 0));

function toRank(supplier: PurchaseSpendSupplier) {
  const priced = supplier.unpriced_count !== supplier.line_count;
  return {
    key: supplier.supplier_id ?? supplier.supplier_name,
    name: supplier.supplier_name || '供应商待核对',
    note: supplier.supplier_category,
    value: priced ? `${formatMoney(supplier.amount)} ${unit.value}` : '待计价',
    percent: largest.value > 0 ? Math.min(100, (Number(supplier.amount) / largest.value) * 100) : 0
  };
}
const ranks = computed(() => (expanded.value ? suppliers.value : suppliers.value.slice(0, TOP)).map(toRank));

const subtitle = computed(() => {
  const parts = [range(active.value)];
  if (!statusOf(active.value)) {
    parts.push(`${current.value?.supplier_count ?? 0} 家供应商`);
    if (suppliers.value.length) parts.push(expanded.value ? '按金额从高到低' : '金额前五家');
  }
  return parts.join(' · ');
});
const moreText = computed(() => {
  const rest = suppliers.value.slice(TOP);
  const amount = rest.reduce((total, item) => total + Number(item.amount), 0);
  const priced = rest.some(item => item.unpriced_count < item.line_count);
  return `查看其余 ${rest.length} 家${priced ? ` · ${formatMoney(amount)} ${unit.value}` : ''}`;
});
const totalText = computed(() => {
  const partial = current.value?.unpriced_count || reports.value[active.value]?.unknown_date_count;
  return `${partial ? '已统计' : '全部合计'} ${formatMoney(current.value?.amount ?? 0)} ${unit.value}`;
});
const emptyText = (period: SpendPeriod, text: string) => stateLabel(period) || statusOf(period) || text;
</script>

<template>
  <PagePanel title="我的采购汇总" class="spend-overview">
    <template #actions>
      <span class="money-rule text-12px text-secondary">
        本岗可见普通采购 · 按采购确认日统计已计价金额（{{ currencyName(currency) }}）
      </span>
      <OptionSwitch
        v-if="currencies.length > 1"
        v-model="currency"
        label="采购汇总币种"
        :options="currencies.map(value => ({ value, label: currencyName(value) }))"
      />
    </template>
    <div class="periods">
      <StatTile
        v-for="period in spendPeriods"
        :key="period.value"
        :title="`${period.name}采购额`"
        :data-period="period.value"
      >
        <strong class="period-money" :title="periodTitle(period.value)">
          {{ periodMoney(period.value) }}
          <small>{{ unit }}</small>
        </strong>
        <template #notes>
          <span v-if="statusOf(period.value)">{{ statusOf(period.value) }}</span>
          <template v-else-if="reports[period.value]">
            <span>{{ values[period.value]?.supplier_count ?? 0 }} 家供应商</span>
            <span>{{ values[period.value]?.order_count ?? 0 }} 个采购批次</span>
          </template>
          <span v-else>
            {{ stateLabel(period.value) }}
            <ElButton v-if="failed.includes(period.value)" link type="primary" @click="retry">重试</ElButton>
          </span>
          <span>{{ range(period.value) }}</span>
          <span v-if="values[period.value]?.unpriced_count" class="text-warning">
            {{ values[period.value]?.unpriced_count }} 项未计价
          </span>
        </template>
      </StatTile>
    </div>
    <p v-if="reports.year?.unknown_date_count" class="mt-8px text-12px text-warning">
      {{ reports.year.unknown_date_count }} 项采购明细确认日期待核对，未计入期间汇总
    </p>
  </PagePanel>

  <div class="spend-panels">
    <PagePanel title="供应商采购额">
      <template #actions><OptionSwitch v-model="active" label="供应商统计周期" :options="spendPeriods" /></template>
      <p v-if="reports[active]" class="mb-4px text-12px text-secondary">{{ subtitle }}</p>
      <RankList v-if="ranks.length" :items="ranks" />
      <SectionState v-else :text="emptyText(active, '本期暂无供应商采购记录')" />
      <footer
        v-if="reports[active] && (!statusOf(active) || suppliers.length > TOP)"
        class="rankfoot mt-8px flex flex-wrap items-center gap-8px border-t-1 border-line border-solid pt-10px"
      >
        <ElButton
          v-if="suppliers.length > TOP"
          link
          type="primary"
          :aria-expanded="expanded"
          @click="expanded = !expanded"
        >
          {{ expanded ? '收起至前五家' : moreText }}
        </ElButton>
        <b v-if="!statusOf(active)" class="ml-auto font-600">{{ totalText }}</b>
      </footer>
    </PagePanel>
    <PagePanel title="本年采购走势" :note="`${asOf.slice(0, 4)} 年 · 每月已确认的采购金额`">
      <SpendTrend
        v-if="values.year && !statusOf('year')"
        :trend="values.year.trend"
        :as-of="asOf"
        :divisor="divisor"
        :unit="unit"
      />
      <SectionState v-else :text="emptyText('year', '本年暂无采购记录')" />
    </PagePanel>
  </div>
</template>

<style scoped lang="scss">
.periods {
  display: grid;
  gap: 12px;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.spend-panels {
  display: grid;
  align-items: start;
  gap: 12px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

@container (max-width: 760px) {
  .periods,
  .spend-panels {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
