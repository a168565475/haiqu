<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { getSewingActivity } from '@/api/sewingOutsourcingWorkbench';
import PagePanel from '@/components/page/page-panel.vue';
import type { SewingPeriod, SewingWorkbenchActivity } from '@/types/sewingOutsourcingWorkbench';
import type { OutsourcingQuantitySummary } from '@/types/unifiedOutsourcing';
import OptionSwitch from '../../components/option-switch.vue';
import RankList from '../../components/rank-list.vue';
import SectionState from '../../components/section-state.vue';
import StatTile from '../../components/stat-tile.vue';
import { useRequest } from '../../components/use-request';
import { dayRange, periodName, periodOptions } from '../../components/workbench-text';

/** 外发与回货汇总；默认插槽放在加工厂排名旁边 */
defineSlots<{ default: () => unknown }>();
const TOP = 5;
const period = ref<SewingPeriod>('month');
const expanded = ref(false);
const {
  data: report,
  error,
  retry
} = useRequest([period], signal => getSewingActivity(period.value, signal), '加载外发与回货汇总');
watch(report, () => {
  expanded.value = false;
});

const title = computed(() => periodName(period.value));
const range = computed(() => (report.value ? dayRange(report.value.start_date, report.value.end_date) : ''));
const displayQuantity = (value: string) => Number(value).toLocaleString('zh-CN', { maximumFractionDigits: 4 });
const quantities = (rows: OutsourcingQuantitySummary[]) =>
  rows.map(row => `${displayQuantity(row.quantity)} ${row.unit}`).join(' / ');
const multipleUnits = computed(() => (report.value?.quantities.length ?? 0) > 1);

type Factory = SewingWorkbenchActivity['factories'][number];
/** 条形宽度沿用接口的排序口径，混合单位时按有回货的单数比较 */
const rankValue = (factory: Factory) =>
  multipleUnits.value ? factory.order_count : Number(factory.quantities[0]?.quantity ?? 0);

const factories = computed(() => report.value?.factories ?? []);
const ranks = computed(() => {
  const largest = factories.value.length ? rankValue(factories.value[0]) : 0;
  return factories.value.slice(0, expanded.value ? undefined : TOP).map(factory => ({
    key: factory.id,
    name: factory.name,
    note: `${factory.order_count} 张总单`,
    value: quantities(factory.quantities) || '数量待核对',
    percent: largest > 0 ? (100 * rankValue(factory)) / largest : 0
  }));
});
</script>

<template>
  <PagePanel title="外发与回货汇总" :note="range">
    <template #actions>
      <OptionSwitch v-model="period" label="外发与回货统计周期" :options="periodOptions" />
    </template>
    <SectionState v-if="error" :error="error" @retry="retry" />
    <SectionState v-else-if="!report" loading text="正在加载汇总…" />
    <div v-else class="metrics">
      <StatTile :title="`${title}实际发料`">
        <strong>
          {{ report.dispatch_orders }}
          <small>张总单</small>
        </strong>
        <template #notes>
          <span>{{ report.dispatch_factories }} 家加工厂</span>
          <span>按实际发料日</span>
        </template>
      </StatTile>
      <StatTile :title="`${title}有回货的外协单`">
        <strong>
          {{ report.receipt_orders }}
          <small>张总单</small>
        </strong>
        <template #notes>
          <span>{{ report.receipt_factories }} 家加工厂</span>
          <span>同一总单只计一次</span>
        </template>
      </StatTile>
      <StatTile :title="`${title}实收车缝部位`" class="received">
        <strong v-for="item in report.quantities" :key="item.unit">
          {{ displayQuantity(item.quantity) }}
          <small>{{ item.unit }}</small>
        </strong>
        <strong v-if="!report.quantities.length">{{ report.receipt_events ? '—' : '0' }}</strong>
        <template #notes>
          <span>{{ report.receipt_events }} 次回货</span>
          <span>按实际入库日</span>
        </template>
      </StatTile>
    </div>
  </PagePanel>
  <div class="lower">
    <slot />
    <PagePanel title="加工厂回货" :note="range" class="factory-panel">
      <p class="subtitle mb-4px text-12px text-secondary">
        按实际回货日期统计，{{ multipleUnits ? '按有回货的总单数排序' : '按部位实收数量排序' }}
      </p>
      <RankList v-if="ranks.length" :items="ranks" />
      <SectionState v-else-if="error" text="汇总加载失败" />
      <SectionState v-else :loading="!report" :text="report ? '本期暂无加工厂回货' : ''" />
      <footer
        v-if="report && ranks.length"
        class="mt-8px flex flex-wrap items-center gap-8px border-t-1 border-line border-solid pt-10px"
      >
        <ElButton
          v-if="factories.length > TOP"
          link
          type="primary"
          :aria-expanded="expanded"
          @click="expanded = !expanded"
        >
          {{ expanded ? '收起' : `查看其余 ${factories.length - TOP} 家` }}
        </ElButton>
        <span v-else class="text-secondary">合计</span>
        <b class="ml-auto font-600">
          {{ report.receipt_orders }} 张总单
          <template v-if="report.quantities.length">· {{ quantities(report.quantities) }}</template>
        </b>
      </footer>
    </PagePanel>
  </div>
</template>

<style scoped lang="scss">
.metrics,
.lower {
  display: grid;
  align-items: start;
  gap: 12px;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.metrics {
  align-items: stretch;
}

.lower {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

@container (max-width: 760px) {
  .metrics,
  .lower {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
