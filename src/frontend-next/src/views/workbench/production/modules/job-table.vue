<script setup lang="ts">
import { computed } from 'vue';
import StatusTag from '@/components/list/status-tag.vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { ProductionDashboardCategory, ProductionDashboardPayload } from '@/types/productionDashboard';
import SectionState from '../../components/section-state.vue';
import { jobStatus, quantity, readable, sectionMessage, shortDate } from '../presentation';
import SafeLink from './safe-link.vue';
import StageProgress from './stage-progress.vue';

/** 当前工序的计划和累计进度 */
const props = defineProps<{
  section: ProductionDashboardPayload['sections']['workshop'];
  category: ProductionDashboardCategory;
}>();
const planPages: Record<ProductionDashboardCategory, string> = {
  METAL: 'metalworking',
  SEWING: 'sewing',
  ASSEMBLY: 'assembly'
};
const workshop = computed(() => readable(props.section));
const action = computed(() => (props.category === 'ASSEMBLY' ? '入库' : '报工'));
</script>

<template>
  <PagePanel
    title="当前工序任务"
    :note="workshop ? `展示 ${workshop.items.length} / ${workshop.total} 项` : ''"
    flush
    data-module="production"
  >
    <template v-if="workshop" #actions>
      <RouterLink class="text-primary" :to="`/workshop/plans/${planPages[category]}`">查看全部计划</RouterLink>
    </template>
    <ElTable
      v-if="workshop?.items.length"
      :data="workshop.items"
      row-key="key"
      row-class-name="job-row"
      data-testid="production-job-list"
    >
      <ElTableColumn label="生产任务单号" min-width="126" fixed="left">
        <template #default="{ row }"><SafeLink :href="row.href" :text="row.task_number" /></template>
      </ElTableColumn>
      <ElTableColumn prop="name" label="产品" min-width="130" show-overflow-tooltip />
      <ElTableColumn label="工艺" min-width="90">
        <template #default="{ row }">{{ category === 'ASSEMBLY' ? '成品入库' : row.craft_name || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="计划日期" width="84">
        <template #default="{ row }">{{ shortDate(row.plan_date) }}</template>
      </ElTableColumn>
      <ElTableColumn label="计划量" min-width="90" align="right">
        <template #default="{ row }">{{ quantity(row.required) }} {{ row.unit }}</template>
      </ElTableColumn>
      <ElTableColumn :label="`累计${action}`" min-width="90" align="right">
        <template #default="{ row }">{{ quantity(row.cumulative) }} {{ row.unit }}</template>
      </ElTableColumn>
      <ElTableColumn :label="`当日${action}`" min-width="90" align="right">
        <template #default="{ row }">{{ quantity(row.today) }} {{ row.unit }}</template>
      </ElTableColumn>
      <ElTableColumn label="剩余" min-width="90" align="right">
        <template #default="{ row }">
          <b class="font-600">{{ quantity(row.remaining) }} {{ row.unit }}</b>
        </template>
      </ElTableColumn>
      <ElTableColumn label="进度" min-width="100">
        <template #default="{ row }">
          <StageProgress
            :label="`${row.name}${action}进度`"
            :status="row.progress.state"
            :percentage="row.progress.percent"
            :display="row.progress.label || '进度暂不可用'"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn label="状态" width="104">
        <template #default="{ row }">
          <StatusTag :tone="jobStatus(row.status).tone" :label="jobStatus(row.status).label" />
        </template>
      </ElTableColumn>
    </ElTable>
    <SectionState v-else :text="sectionMessage(section, '当前范围没有车间任务，可调整筛选条件。')" />
  </PagePanel>
</template>
