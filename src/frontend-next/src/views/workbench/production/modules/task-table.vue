<script setup lang="ts">
import { computed } from 'vue';
import TaskColorSummary from '@/components/common/TaskColorSummary.vue';
import StatusTag from '@/components/list/status-tag.vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { ProductionDashboardPayload, ProductionDashboardTask } from '@/types/productionDashboard';
import { taskName, taskProducts, taskQuantities, taskStages } from '@/views/workbench/production/taskProgress';
import SectionState from '../../components/section-state.vue';
import {
  dueText,
  isOverdue,
  quantity,
  readable,
  scheduleText,
  sectionMessage,
  shortDate,
  taskTone
} from '../presentation';
import SafeLink from './safe-link.vue';
import StageProgress from './stage-progress.vue';

/** 生产任务清单：交期、五个阶段的进度和状态一行看完 */
const props = defineProps<{
  section: ProductionDashboardPayload['sections']['tasks'];
  title: string;
  emptyText: string;
  /** 状态下面补充排产情况 */
  withSchedule?: boolean;
}>();
const tasks = computed(() => readable(props.section));

const stageColumns = [
  { key: 'metal', title: '金工' },
  { key: 'cutting', title: '裁剪' },
  { key: 'sewing', title: '车缝' },
  { key: 'assembly_report', title: '装配报工' },
  { key: 'assembly', title: '成品入库' }
] as const;
type Task = ProductionDashboardTask;
const stageOf = (task: Task, key: string) => taskStages(task).find(stage => stage.key === key);
const quantities = (task: Task) => taskQuantities(task).map(([unit, total]) => `${quantity(total)} ${unit}`);
const hasColor = (task: Task) => task.products.length > 1 || task.products.some(item => item.color);
</script>

<template>
  <PagePanel
    :title="title"
    :note="tasks ? `展示 ${tasks.items.length} / ${tasks.total} 单` : ''"
    flush
    data-module="production"
  >
    <template v-if="tasks" #actions>
      <RouterLink class="text-primary" to="/production-tasks">查看任务列表</RouterLink>
    </template>
    <ElTable
      v-if="tasks?.items.length"
      class="task-table"
      :data="tasks.items"
      row-key="id"
      data-testid="production-task-list"
    >
      <ElTableColumn label="生产任务单号" min-width="126" fixed="left">
        <template #default="{ row }"><SafeLink :href="row.href" :text="row.task_number" /></template>
      </ElTableColumn>
      <ElTableColumn label="产品" min-width="130" show-overflow-tooltip>
        <template #default="{ row }">{{ taskName(row) }}</template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="86">
        <template #default="{ row }">
          <TaskColorSummary v-if="hasColor(row)" :products="taskProducts(row)" quantity-label="订单量" />
          <template v-else>—</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="订单量" min-width="86" align="right">
        <template #default="{ row }">
          <span v-for="text in quantities(row)" :key="text" class="block">{{ text }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="交期" width="100">
        <template #default="{ row }">
          {{ shortDate(row.delivery_date) }}
          <small class="block text-12px" :class="isOverdue(row) ? 'text-danger' : 'text-secondary'">
            {{ dueText(row) }}
          </small>
        </template>
      </ElTableColumn>
      <ElTableColumn v-for="stage in stageColumns" :key="stage.key" :label="stage.title" min-width="84">
        <template #default="{ row }">
          <span :data-stage="stage.key" class="block">
            <StageProgress
              :label="`${row.task_number} ${stage.title}`"
              :status="stageOf(row, stage.key)?.state ?? ''"
              :percentage="stageOf(row, stage.key)?.percent ?? null"
              :display="stageOf(row, stage.key)?.label"
            />
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="任务状态" width="112">
        <template #default="{ row }">
          <StatusTag :tone="taskTone(row.status)" :label="row.status_display" />
          <small v-if="withSchedule" class="block text-12px text-secondary">{{ scheduleText(row) }}</small>
        </template>
      </ElTableColumn>
    </ElTable>
    <SectionState v-else :text="sectionMessage(section, emptyText)" />
    <p v-if="tasks?.items.length" class="px-16px py-8px text-12px text-secondary">
      各阶段分开统计：装配报工不等于成品入库，入库也不等于交货。
    </p>
  </PagePanel>
</template>
