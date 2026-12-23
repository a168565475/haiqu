<script setup lang="ts">
import { computed } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { ProductionDashboardCategory, ProductionDashboardPayload } from '@/types/productionDashboard';
import OptionSwitch from '../../components/option-switch.vue';
import SectionState from '../../components/section-state.vue';
import StatTile from '../../components/stat-tile.vue';
import { quantity, readable, sectionMessage, shortDate } from '../presentation';
import AttentionPanel from './attention-panel.vue';
import JobTable from './job-table.vue';
import ReceiptTable from './receipt-table.vue';
import ReportTable from './report-table.vue';

const props = defineProps<{
  data: ProductionDashboardPayload;
  category: ProductionDashboardCategory;
  loading: boolean;
}>();
const emit = defineEmits<{ selectCategory: [category: ProductionDashboardCategory] }>();
const processes: Array<{ value: ProductionDashboardCategory; label: string }> = [
  { value: 'METAL', label: '金工' },
  { value: 'SEWING', label: '缝纫' },
  { value: 'ASSEMBLY', label: '装配' }
];

const assembly = computed(() => props.category === 'ASSEMBLY');
const workshop = computed(() => readable(props.data.sections.workshop));
/** 装配看成品入库，其他车间看报工，两种数量不混在一起 */
const output = computed(() => {
  const { receipts, reports } = props.data.sections;
  const section = assembly.value ? receipts : reports;
  const summary = readable<{ items: unknown[]; total: number }>(section);
  return {
    title: assembly.value ? '当日成品入库记录' : '当日报工记录',
    note: summary ? `展示 ${summary.items.length} / ${summary.total} 笔` : '',
    message: sectionMessage(section, assembly.value ? '所选生产日期暂无成品入库记录' : '所选生产日期暂无报工记录'),
    link: assembly.value
      ? { to: '/inventory/finished-goods?tab=records', text: '查看入库记录' }
      : { to: `/workshop/work-reports/days/${props.data.filters.production_date}`, text: '查看报工记录' },
    visible: summary !== null
  };
});
const receiptRows = computed(() => readable(props.data.sections.receipts)?.items ?? []);
const reportRows = computed(() => readable(props.data.sections.reports)?.items ?? []);
const dayCount = computed(() =>
  assembly.value
    ? readable(props.data.sections.receipts)?.today_count
    : readable(props.data.sections.reports)?.report_count
);
</script>

<template>
  <div class="flex flex-none flex-wrap items-center gap-12px">
    <OptionSwitch
      :model-value="category"
      label="车间工序"
      :options="processes"
      :disabled="loading"
      @update:model-value="emit('selectCategory', $event)"
    />
    <span class="text-secondary">
      {{ assembly ? '按产品查看成品入库，数量与报工分别统计' : '按产品和工序查看报工记录' }}
    </span>
  </div>
  <div class="stats">
    <StatTile title="当前工序计划">
      <strong>
        {{ quantity(workshop?.plan_count) }}
        <small>项</small>
      </strong>
    </StatTile>
    <StatTile :title="assembly ? '当日入库' : '全部车间当日报工'">
      <strong>
        {{ quantity(dayCount) }}
        <small>笔</small>
      </strong>
    </StatTile>
    <StatTile title="统计日期">
      <strong>{{ shortDate(data.filters.production_date) }}</strong>
    </StatTile>
  </div>
  <div class="board-pair">
    <AttentionPanel :section="data.sections.tasks" title="现场关注" empty-text="已加载任务中暂无重点关注项" />
    <PagePanel :title="output.title" :note="output.note" flush data-module="output">
      <template v-if="output.visible" #actions>
        <RouterLink class="text-primary" :to="output.link.to">{{ output.link.text }}</RouterLink>
      </template>
      <ReceiptTable v-if="assembly && receiptRows.length" :items="receiptRows" />
      <ReportTable v-else-if="!assembly && reportRows.length" :items="reportRows" />
      <SectionState v-else :text="output.message" />
    </PagePanel>
  </div>
  <JobTable class="flex-none" :section="data.sections.workshop" :category="category" />
</template>

<style scoped>
.stats,
.board-pair {
  display: grid;
  flex: none;
  gap: 12px;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.board-pair {
  align-items: start;
  grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
}

@container (max-width: 900px) {
  .board-pair {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
