<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { getMerchandiserOverview } from '@/api/merchandiserWorkbench';
import { useAuthStore } from '@/stores/auth';
import type { MerchandiserFollow, MerchandiserSelection, MerchandiserTodo } from '@/types/merchandiserWorkbench';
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

const todoItems: Array<Omit<TodoItem<MerchandiserTodo>, 'count'>> = [
  { key: 'past', title: '生产任务已过交期', unit: '张', hint: '交期已过，任务未完成', tone: 'danger' },
  { key: 'late', title: '包材逾期未到齐', unit: '行', hint: '已过预计交期，仍有欠数', tone: 'danger' },
  { key: 'need', title: '包材待下单', unit: '项', hint: '需求未买足的材料', tone: 'warning' },
  { key: 'soon', title: '包材临近到货', unit: '行', hint: '今天至未来三天' },
  { key: 'owing', title: '丝印厂待交', unit: '张', hint: '已发裁片尚在丝印厂' }
];
const followItems: Array<Omit<TodoItem<MerchandiserFollow>, 'count'>> = [
  { key: 'unsent', title: '丝印待发', unit: '张' },
  { key: 'returns', title: '包材退货待处理', unit: '行' },
  { key: 'ordinary', title: '普通采购到货异常', tip: '普通采购逾期未到齐', unit: '行' }
];
const NO_ACCESS = '无查看权限';

const auth = useAuthStore();
const {
  data: summary,
  error,
  retry
} = useRequest([() => auth.identityGeneration], getMerchandiserOverview, '加载跟单工作台');
const selection = ref<MerchandiserSelection | null>(null);
watch(
  () => auth.identityGeneration,
  () => {
    selection.value = null;
  }
);

const todos = computed(() =>
  todoItems.map(item => {
    const count = summary.value?.counts[item.key];
    return { ...item, count, hint: count === null ? NO_ACCESS : item.hint };
  })
);
const follow = computed(() =>
  followItems.map(item => ({ ...item, count: summary.value?.counts[item.key], hint: NO_ACCESS }))
);
const selectionKey = computed(() => {
  const { category, date, period, supplier_id: supplier } = selection.value ?? {};
  return [category, date, period, supplier].join('/');
});

function openQueue(key: MerchandiserTodo | MerchandiserFollow) {
  const item = [...todoItems, ...followItems].find(row => row.key === key);
  if (item) selection.value = { category: key, title: item.tip ?? item.title, unit: item.unit };
}

function openDay(date: string) {
  selection.value = { category: 'day', title: `${shortDay(date)} 交期任务`, date, unit: '张任务' };
}
</script>

<template>
  <WorkbenchFrame
    title="跟单工作台"
    note="本人跟进的生产任务"
    :date="summary?.as_of"
    :loading="!summary"
    :error="error"
    @retry="retry"
  >
    <template v-if="summary">
      <TodoStrip title="我的待办" :items="todos" @select="openQueue" />
      <ActivityOverview :key="auth.identityGeneration" @select="selection = $event">
        <WeekPanel
          title="未来七天任务交期"
          hint="按任务交期查看仍需跟进的生产任务"
          :days="summary.upcoming"
          :today="summary.as_of"
          unit="张任务"
          total-label="七天内到期"
          @select="openDay"
        />
      </ActivityOverview>
      <ItemsDialog v-if="selection" :key="selectionKey" :selection="selection" @close="selection = null" />
    </template>
    <template #rail>
      <FollowList title="需要跟进" :items="follow" @select="openQueue" />
      <MessagePanel />
    </template>
  </WorkbenchFrame>
</template>
