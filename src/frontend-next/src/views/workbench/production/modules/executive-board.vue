<script setup lang="ts">
import { computed, useTemplateRef } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { ProductionDashboardPayload } from '@/types/productionDashboard';
import SectionState from '../../components/section-state.vue';
import type { TodoItem } from '../../components/todo-item';
import TodoStrip from '../../components/todo-strip.vue';
import WeekBars from '../../components/week-bars.vue';
import { dateInShanghai, readable, sectionMessage } from '../presentation';
import OutsourcingPanel from './outsourcing-panel.vue';
import ReceiptPanel from './receipt-panel.vue';
import TaskTable from './task-table.vue';
import TodoPanel from './todo-panel.vue';

type Figure = 'overdue' | 'due-soon' | 'total' | 'outsourcing' | 'output';

const props = defineProps<{ data: ProductionDashboardPayload }>();
const emit = defineEmits<{ openDay: [date: string] }>();
const areas = {
  production: useTemplateRef<HTMLElement>('productionArea'),
  outsourcing: useTemplateRef<HTMLElement>('outsourcingArea'),
  output: useTemplateRef<HTMLElement>('outputArea')
};
const tasks = computed(() => readable(props.data.sections.tasks));
const today = computed(() => dateInShanghai(props.data.generated_at));
const scope = computed(() => {
  const { days, q } = props.data.filters;
  return `未来 ${days} 天及历史逾期${q ? ' · 含单号精确匹配' : ''} · 按可查看范围`;
});

const figures = computed<Array<TodoItem<Figure>>>(() => {
  const counts = tasks.value?.counts;
  const outsourcing = readable(props.data.sections.outsourcing);
  return [
    { key: 'overdue', title: '交期已过', count: counts?.overdue, unit: '单', tone: 'danger' },
    { key: 'due-soon', title: '未来 3 天到期', count: counts?.due_soon, unit: '单', tone: 'warning' },
    { key: 'total', title: '范围内任务', count: tasks.value?.total, unit: '单' },
    {
      key: 'outsourcing',
      title: '外发待回',
      count: outsourcing?.pending_count,
      unit: '单',
      hint: outsourcing?.overdue_count ? `${outsourcing.overdue_count} 单逾期` : undefined
    },
    { key: 'output', title: '今日成品入库', count: readable(props.data.sections.receipts)?.today_count, unit: '笔' }
  ];
});

function showFigure(key: Figure) {
  const area = key === 'outsourcing' || key === 'output' ? areas[key] : areas.production;
  area.value?.scrollIntoView?.({ block: 'start' });
}
</script>

<template>
  <TodoStrip class="flex-none" title="当前情况" :note="scope" :items="figures" @select="showFigure" />
  <div class="board-pair">
    <TodoPanel :refresh-key="data.generated_at" />
    <PagePanel title="交付节奏" :note="`未来 ${data.filters.days} 天每天到期的任务`" data-module="delivery">
      <template v-if="tasks">
        <WeekBars :days="tasks.due_series" :today="today" unit="单到期任务" @select="emit('openDay', $event)" />
        <dl class="mt-10px flex flex-wrap gap-x-20px gap-y-4px border-t-1 border-line border-solid pt-10px">
          <div v-for="item in tasks.status_distribution" :key="item.status" class="flex gap-6px">
            <dt class="text-secondary">{{ item.label }}</dt>
            <dd class="font-600">{{ item.count }}</dd>
          </div>
        </dl>
        <p class="mt-6px text-12px text-secondary">点某一天看当天的任务；历史逾期不在柱形里。</p>
      </template>
      <SectionState v-else :text="sectionMessage(data.sections.tasks, '当前范围没有交期任务')" />
    </PagePanel>
  </div>
  <div ref="productionArea" class="flex-none">
    <TaskTable :section="data.sections.tasks" title="厂内进度" empty-text="当前范围没有生产任务" with-schedule />
  </div>
  <div class="board-pair">
    <div ref="outsourcingArea" class="min-w-0"><OutsourcingPanel :data="data" /></div>
    <div ref="outputArea" class="min-w-0"><ReceiptPanel :data="data" /></div>
  </div>
</template>

<style scoped>
.board-pair {
  display: grid;
  flex: none;
  align-items: start;
  gap: 12px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

@container (max-width: 900px) {
  .board-pair {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
