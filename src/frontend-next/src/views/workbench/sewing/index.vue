<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { getSewingOverview } from '@/api/sewingOutsourcingWorkbench';
import { useAuthStore } from '@/stores/auth';
import type { SewingFollow, SewingQueue, SewingTodo } from '@/types/sewingOutsourcingWorkbench';
import FollowList from '../components/follow-list.vue';
import MessagePanel from '../components/message-panel.vue';
import type { TodoItem } from '../components/todo-item';
import TodoStrip from '../components/todo-strip.vue';
import { useRequest } from '../components/use-request';
import WeekPanel from '../components/week-panel.vue';
import WorkbenchFrame from '../components/workbench-frame.vue';
import { shortDay } from '../components/workbench-text';
import ActivityOverview from './modules/activity-overview.vue';
import ItemsDialog from './modules/items-dialog.vue';

const todoItems: Array<Omit<TodoItem<SewingTodo>, 'count'>> = [
  { key: 'overdue', title: '逾期未回齐', unit: '张', hint: '已过预计回货日', tone: 'danger' },
  { key: 'today', title: '今天应回', unit: '张', hint: '预计今天回货', tone: 'warning' },
  { key: 'send', title: '待发料', unit: '张', hint: '含未发和待补发' },
  { key: 'soon', title: '临近应回', unit: '张', hint: '明天起三天内' },
  { key: 'working', title: '在外待回', unit: '张', hint: '已发料或部分回货，待回齐' }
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
  retry
} = useRequest([() => auth.identityGeneration], getSewingOverview, '加载车缝外协工作台');
const selection = ref<{ key: SewingQueue; title: string; date?: string } | null>(null);
watch(
  () => auth.identityGeneration,
  () => {
    selection.value = null;
  }
);

const todos = computed(() => todoItems.map(item => ({ ...item, count: summary.value?.counts[item.key] })));
const follow = computed(() => followItems.map(item => ({ ...item, count: summary.value?.counts[item.key] })));

function openQueue(key: SewingTodo | SewingFollow) {
  const title = [...todoItems, ...followItems].find(item => item.key === key)?.title ?? '';
  selection.value = { key, title };
}

function openDay(date: string) {
  selection.value = { key: 'upcoming', title: `${shortDay(date)} 应回`, date };
}
</script>

<template>
  <WorkbenchFrame title="车缝外协工作台" :date="summary?.as_of" :loading="!summary" :error="error" @retry="retry">
    <template v-if="summary">
      <TodoStrip title="我的待办" :items="todos" @select="openQueue" />
      <ActivityOverview>
        <WeekPanel
          title="未来七天应回"
          hint="按预计回货日看仍有部位未回齐的外协单"
          :days="summary.upcoming"
          :today="summary.as_of"
          unit="张总单"
          total-label="七天内需跟进"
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
