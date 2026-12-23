<script setup lang="ts">
import { computed, useTemplateRef } from 'vue';
import type { ProductionDashboardFocus, ProductionDashboardPayload } from '@/types/productionDashboard';
import type { TodoItem } from '../../components/todo-item';
import TodoStrip from '../../components/todo-strip.vue';
import { readable } from '../presentation';
import AttentionPanel from './attention-panel.vue';
import OutsourcingPanel from './outsourcing-panel.vue';
import TaskTable from './task-table.vue';

type Metric = 'overdue' | 'due-soon' | 'unscheduled' | 'outsourcing';

const props = defineProps<{ data: ProductionDashboardPayload; focus: ProductionDashboardFocus; loading: boolean }>();
const emit = defineEmits<{ selectFocus: [focus: ProductionDashboardFocus] }>();
const outsourcingPanel = useTemplateRef<HTMLElement>('outsourcingPanel');
const filters: Partial<Record<Metric, ProductionDashboardFocus>> = {
  overdue: 'OVERDUE',
  'due-soon': 'DUE_SOON',
  unscheduled: 'UNSCHEDULED'
};

const metrics = computed(() => {
  const counts = readable(props.data.sections.tasks)?.counts;
  const rows: Array<TodoItem<Metric>> = [
    { key: 'overdue', title: '交期已过', count: counts?.overdue, unit: '单', hint: '未完成，优先协调', tone: 'danger' },
    {
      key: 'due-soon',
      title: '未来 3 天到期',
      count: counts?.due_soon,
      unit: '单',
      hint: '今天起 3 天',
      tone: 'warning'
    },
    { key: 'unscheduled', title: '待排产', count: counts?.unscheduled, unit: '单', hint: '还没有有效排产' },
    {
      key: 'outsourcing',
      title: '委外待回货',
      count: readable(props.data.sections.outsourcing)?.pending_count,
      unit: '单',
      hint: '按外发单统计'
    }
  ];
  return rows.map(row => {
    const filter = filters[row.key];
    const missing = row.count === null || row.count === undefined;
    return {
      ...row,
      hint: missing ? '暂无可用数据' : row.hint,
      disabled: missing || props.loading,
      pressed: filter ? props.focus === filter : undefined
    };
  });
});

function select(key: Metric) {
  const filter = filters[key];
  if (filter) emit('selectFocus', filter);
  else outsourcingPanel.value?.scrollIntoView?.({ block: 'nearest' });
}
</script>

<template>
  <TodoStrip
    class="flex-none"
    title="今天要协调"
    :note="focus === 'ALL' ? '点数字只看这一类任务' : '再点一次恢复全部任务'"
    :items="metrics"
    @select="select"
  />
  <div class="board-pair">
    <AttentionPanel :section="data.sections.tasks" title="今日协调重点" empty-text="已加载任务中暂无需优先协调的事项" />
    <div ref="outsourcingPanel" class="min-w-0"><OutsourcingPanel :data="data" /></div>
  </div>
  <TaskTable
    class="flex-none"
    :section="data.sections.tasks"
    title="优先处理的生产任务"
    empty-text="当前筛选范围暂无生产任务"
  />
</template>

<style scoped>
.board-pair {
  display: grid;
  flex: none;
  align-items: start;
  gap: 12px;
  grid-template-columns: minmax(0, 2fr) minmax(0, 3fr);
}

@container (max-width: 900px) {
  .board-pair {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
