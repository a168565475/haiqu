<script setup lang="ts">
import { computed } from 'vue';
import FactList from '@/components/page/fact-list.vue';
import type { LookupExtra } from '@/types/outreach';

/** 查联系人时顺带查到的展会记录和海关进口摘要 */
const props = defineProps<{ extra: LookupExtra }>();

const customsFacts = computed(() => {
  const { customs } = props.extra;
  if (!customs) return [];
  const suppliers = customs.suppliers.map(
    item =>
      `${item.company} · ${item.country || '—'} · ${item.trade_count ?? '—'} 条 · ${item.latest_trade_date || '—'}`
  );
  return [
    { label: '海关里的公司', value: customs.matched.join('、') },
    { label: '时间', value: `${customs.period.start || '—'} ~ ${customs.period.end || '—'}` },
    {
      label: '进口记录',
      value: `${customs.trade_count ?? '—'} 条${customs.peak_month ? ` · 最多 ${customs.peak_month}` : ''}`
    },
    { label: '来源国', value: customs.main_countries.join('、') },
    { label: '产品', value: customs.top_products.map(item => `${item.hs_code} ${item.product}`).join('\n') },
    { label: '供应商', value: suppliers.join('\n') }
  ];
});
</script>

<template>
  <div v-if="extra.exhibitions.length || extra.customs" class="grid grid-cols-2 gap-24px">
    <section v-if="extra.exhibitions.length">
      <h4 class="mb-8px font-600">展会记录</h4>
      <ul class="flex-col gap-4px">
        <li v-for="(fair, index) in extra.exhibitions" :key="index">
          {{ fair.fair }}
          <span class="text-secondary">· {{ [fair.company, fair.country].filter(Boolean).join(' · ') }}</span>
        </li>
      </ul>
    </section>
    <section v-if="extra.customs">
      <h4 class="mb-8px font-600">海关进口</h4>
      <FactList :facts="customsFacts" :label-width="88" />
    </section>
  </div>
</template>
