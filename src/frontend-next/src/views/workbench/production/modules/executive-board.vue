<script setup lang="ts">
import { computed, useTemplateRef, watch } from 'vue';
import { AlarmClock, Calendar, Document, Goods, Promotion } from '@element-plus/icons-vue';
import { fetchProductionBoard } from '@/api/boards';
import PagePanel from '@/components/page/page-panel.vue';
import type { ProductionDashboardPayload } from '@/types/productionDashboard';
import FlowCard from '../../components/flow-card.vue';
import type { FlowTone } from '../../components/flow-card.vue';
import SectionState from '../../components/section-state.vue';
import { useRequest } from '../../components/use-request';
import WeekTrend from '../../components/week-trend.vue';
import { dateInShanghai, readable, sectionMessage } from '../presentation';
import { openOrders } from '../order-pressure';
import OutsourcingPanel from './outsourcing-panel.vue';
import PressurePanels from './pressure-panels.vue';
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

const {
  data: board,
  error: boardError,
  retry: retryBoard,
  refresh: refreshBoard
} = useRequest([], async signal => (await fetchProductionBoard(signal)).orders, '统计各工序');
// 跟着主数据一起刷新
watch(() => props.data.generated_at, refreshBoard);
const summary = computed(() => {
  const orders = board.value?.data;
  return orders ? { open: openOrders(orders), late: orders.counts.overdue, soon: orders.counts.due_soon } : null;
});

const figures = computed(() => {
  const counts = tasks.value?.counts;
  const outsourcing = readable(props.data.sections.outsourcing);
  const late = outsourcing?.overdue_count;
  const rows: Array<{
    key: Figure;
    title: string;
    count: number | undefined;
    unit: string;
    icon: typeof Goods;
    tone: FlowTone;
    note?: string;
  }> = [
    { key: 'overdue', title: '交期已过', count: counts?.overdue, unit: '单', icon: AlarmClock, tone: 'late' },
    { key: 'due-soon', title: '未来 3 天到期', count: counts?.due_soon, unit: '单', icon: Calendar, tone: 'today' },
    { key: 'total', title: '范围内任务', count: tasks.value?.total, unit: '单', icon: Document, tone: 'normal' },
    {
      key: 'outsourcing',
      title: '外发待回',
      count: outsourcing?.pending_count,
      unit: '单',
      icon: Promotion,
      tone: late ? 'late' : 'normal',
      note: late ? `${late} 单逾期` : undefined
    },
    {
      key: 'output',
      title: '今日成品入库',
      count: readable(props.data.sections.receipts)?.today_count,
      unit: '笔',
      icon: Goods,
      tone: 'normal'
    }
  ];
  return rows.map(row => {
    if (row.count === undefined) return { ...row, tone: 'hidden' as const, note: '暂无可用数据' };
    return row.count ? row : { ...row, tone: 'idle' as const };
  });
});

function showFigure(key: Figure) {
  const area = key === 'outsourcing' || key === 'output' ? areas[key] : areas.production;
  area.value?.scrollIntoView?.({ block: 'start' });
}
</script>

<template>
  <p v-if="summary" class="headline flex-none text-15px">
    <b class="font-600">{{ summary.open }}</b>
    张单在做
    <span v-if="summary.late" class="text-danger">，{{ summary.late }} 张已过交期</span>
    <template v-if="summary.soon">，{{ summary.soon }} 张七天内要交</template>
  </p>
  <PressurePanels class="flex-none" :section="board" :error="boardError" @retry="retryBoard" />
  <PagePanel class="flex-none" title="当前情况" :note="scope">
    <div class="figures">
      <FlowCard
        v-for="item in figures"
        :key="item.key"
        :icon="item.icon"
        :title="item.title"
        :count="item.count"
        :unit="item.unit"
        :tone="item.tone"
        :note="item.note"
        :data-key="item.key"
        @click="showFigure(item.key)"
      />
    </div>
  </PagePanel>
  <div class="board-pair">
    <TodoPanel :refresh-key="data.generated_at" />
    <PagePanel title="交付节奏" :note="`未来 ${data.filters.days} 天每天到期的任务`" data-module="delivery">
      <template v-if="tasks">
        <WeekTrend :days="tasks.due_series" :today="today" unit="单到期任务" @select="emit('openDay', $event)" />
        <dl class="mt-10px flex flex-wrap gap-x-20px gap-y-4px border-t-1 border-line border-solid pt-10px">
          <div v-for="item in tasks.status_distribution" :key="item.status" class="flex gap-6px">
            <dt class="text-secondary">{{ item.label }}</dt>
            <dd class="font-600">{{ item.count }}</dd>
          </div>
        </dl>
        <p class="mt-6px text-12px text-secondary">点某一天看当天的任务；历史逾期不在图里。</p>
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
.figures {
  display: grid;
  gap: 12px;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
}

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
