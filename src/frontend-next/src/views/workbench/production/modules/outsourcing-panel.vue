<script setup lang="ts">
import { computed } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { ProductionDashboardOutsourcingItem, ProductionDashboardPayload } from '@/types/productionDashboard';
import SectionState from '../../components/section-state.vue';
import { dateInShanghai, quantity, readable, sectionMessage, shortDate } from '../presentation';
import SafeLink from './safe-link.vue';

/** 待回货的外发单；只列已回了多少，不和发出的原料相减 */
const props = defineProps<{ data: ProductionDashboardPayload }>();
const section = computed(() => props.data.sections.outsourcing);
const outsourcing = computed(() => readable(section.value));
const today = computed(() => dateInShanghai(props.data.generated_at));

type Item = ProductionDashboardOutsourcingItem;
const isLate = (item: Item) => item.delivery_date !== null && item.delivery_date < today.value;
const returned = (item: Item) =>
  item.quantities.map(part => [part.name, quantity(part.quantity), part.unit].filter(Boolean).join(' '));
const note = computed(() => {
  const summary = outsourcing.value;
  if (!summary) return '';
  const late = summary.overdue_count ? `，${summary.overdue_count} 单逾期` : '';
  return `${summary.pending_count} 单待回${late}；展示 ${summary.items.length} / ${summary.total} 单`;
});
</script>

<template>
  <PagePanel title="委外待回货" :note="note" flush data-module="outsourcing">
    <template v-if="outsourcing" #actions>
      <RouterLink class="text-primary" to="/workshop/outsourcing">查看委外列表</RouterLink>
    </template>
    <ElTable v-if="outsourcing?.items.length" :data="outsourcing.items" row-key="row_key" max-height="300">
      <ElTableColumn label="外发单号" min-width="116">
        <template #default="{ row }"><SafeLink :href="row.href" :text="row.order_number" /></template>
      </ElTableColumn>
      <ElTableColumn label="加工厂" min-width="100" show-overflow-tooltip>
        <template #default="{ row }">{{ row.factory_names.join('、') || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="预计回货" width="92">
        <template #default="{ row }">
          {{ shortDate(row.delivery_date) }}
          <small v-if="isLate(row)" class="block text-12px text-danger">回货已逾期</small>
        </template>
      </ElTableColumn>
      <ElTableColumn label="已回货" min-width="120">
        <template #default="{ row }">
          <span v-for="text in returned(row)" :key="text" class="block">{{ text }}</span>
          <span v-if="row.receipt_state === 'UNKNOWN'" class="text-secondary">回货数量待核实</span>
          <template v-else-if="!row.quantities.length">—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn prop="status_display" label="状态" width="84" />
    </ElTable>
    <SectionState v-else :text="sectionMessage(section, '当前范围暂无待回货外发单')" />
  </PagePanel>
</template>
