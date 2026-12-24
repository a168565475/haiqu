<script setup lang="ts">
import { computed, onDeactivated, ref, watch } from 'vue';
import { AlarmClock, Calendar, OfficeBuilding, Promotion, Van } from '@element-plus/icons-vue';
import { getSewingOverview } from '@/api/sewingOutsourcingWorkbench';
import { onPageReturn } from '@/composables/usePageActive';
import { useAuthStore } from '@/stores/auth';
import type { SewingFollow, SewingQueue, SewingTodo } from '@/types/sewingOutsourcingWorkbench';
import FlowGroup from '../components/flow-group.vue';
import type { FlowStep } from '../components/flow-group.vue';
import FollowList from '../components/follow-list.vue';
import MessagePanel from '../components/message-panel.vue';
import type { TodoItem } from '../components/todo-item';
import { useRequest } from '../components/use-request';
import WeekPanel from '../components/week-panel.vue';
import WorkbenchFrame from '../components/workbench-frame.vue';
import { shortDay } from '../components/workbench-text';
import ActivityOverview from './modules/activity-overview.vue';
import ItemsDialog from './modules/items-dialog.vue';
import UnorderedTasks from './modules/unordered-tasks.vue';
import UrgentOrders from './modules/urgent-orders.vue';

const steps: Array<Omit<FlowStep<SewingTodo>, 'count'>> = [
  { key: 'send', title: '待发料', unit: '张', icon: Promotion, tone: 'normal', note: '含未发和待补发' },
  { key: 'working', title: '在外待回', unit: '张', icon: OfficeBuilding, tone: 'normal', note: '已发料，还没回齐' },
  { key: 'soon', title: '临近应回', unit: '张', icon: Van, tone: 'normal', note: '明天起三天内' },
  { key: 'today', title: '今天应回', unit: '张', icon: Calendar, tone: 'today', note: '预计今天回货' },
  { key: 'overdue', title: '逾期未回齐', unit: '张', icon: AlarmClock, tone: 'late', note: '已过预计回货日' }
];
const followItems: Array<Omit<TodoItem<SewingFollow>, 'count'>> = [
  { key: 'late_send', title: '已过计划发料日', unit: '张' },
  { key: 'today_send', title: '今天计划发料', unit: '张' },
  { key: 'partial', title: '部分已发，仍需补发', unit: '张' }
];

const auth = useAuthStore();
const {
  data: summary,
  error,
  retry,
  refresh
} = useRequest([() => auth.identityGeneration], getSewingOverview, '加载车缝外协工作台');
const selection = ref<{ key: SewingQueue; title: string; date?: string } | null>(null);
watch(
  () => auth.identityGeneration,
  () => {
    selection.value = null;
  }
);

// 看完外协单再回来：数字要是新的
onPageReturn(refresh);
onDeactivated(() => {
  selection.value = null;
});

const flow = computed(() => {
  const counts = summary.value?.counts;
  return steps.map(step => ({
    ...step,
    count: counts?.[step.key],
    wait: step.key === 'send' && counts?.late_send ? `${counts.late_send} 张已过计划发料日` : ''
  }));
});
/** 在跟的外协单：没发完的和没回齐的，同一张可能两样都有，不能相加 */
const idle = computed(() => !summary.value?.counts.send && !summary.value?.counts.working);
const follow = computed(() => followItems.map(item => ({ ...item, count: summary.value?.counts[item.key] })));

function openQueue(key: SewingTodo | SewingFollow) {
  const title = [...steps, ...followItems].find(item => item.key === key)?.title ?? '';
  selection.value = { key, title };
}

function openDay(date: string) {
  selection.value = { key: 'upcoming', title: `${shortDay(date)} 应回`, date };
}
</script>

<template>
  <WorkbenchFrame title="车缝外协工作台" :date="summary?.as_of" :loading="!summary" :error="error" @retry="retry">
    <template #heading>
      <p v-if="summary" class="headline text-15px">
        <span v-if="summary.unordered?.tasks.length" :class="{ 'text-danger': summary.unordered.late }">
          <b class="font-600">{{ summary.unordered.tasks.length }}</b>
          张任务该开外协单还没开，
        </span>
        <template v-if="idle">手上没有在跟的车缝外协单</template>
        <template v-else>
          <span v-if="summary.counts.overdue" class="text-danger">{{ summary.counts.overdue }} 张逾期没回齐，</span>
          {{ summary.counts.working }} 张在外待回，{{ summary.counts.send }} 张待发料
        </template>
      </p>
    </template>
    <template v-if="summary">
      <FlowGroup title="外协单走到哪一步" chain :steps="flow" @select="openQueue" />
      <UnorderedTasks :overview="summary" />
      <UrgentOrders :overview="summary" />
      <ActivityOverview>
        <WeekPanel
          title="未来七天应回"
          hint="按预计回货日看仍有部位未回齐的外协单"
          :days="summary.upcoming"
          :today="summary.as_of"
          unit="张总单"
          total-label="七天内需跟进"
          empty-text="未来七天没有该回货的外协单。"
          @select="openDay"
        />
      </ActivityOverview>
      <ItemsDialog
        v-if="selection"
        :key="selection.key + (selection.date ?? '')"
        :category="selection.key"
        :title="selection.title"
        :date="selection.date"
        :as-of="summary.as_of"
        @close="selection = null"
      />
    </template>
    <template #rail>
      <FollowList title="发料跟进" :items="follow" @select="openQueue" />
      <MessagePanel />
    </template>
  </WorkbenchFrame>
</template>
