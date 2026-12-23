<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { getPurchaseWorkbench } from '@/api/purchaseWorkbench';
import { useAuthStore } from '@/stores/auth';
import type { PurchaseFollowKey, PurchaseTodoKey, PurchaseWorkbenchCategory } from '@/types/purchaseWorkbench';
import FollowList from '../components/follow-list.vue';
import MessagePanel from '../components/message-panel.vue';
import type { TodoItem } from '../components/todo-item';
import TodoStrip from '../components/todo-strip.vue';
import { useRequest } from '../components/use-request';
import WorkbenchFrame from '../components/workbench-frame.vue';
import ItemsDialog from './modules/items-dialog.vue';
import SpendOverview from './modules/spend-overview.vue';

const todoItems: Array<Pick<TodoItem<PurchaseTodoKey>, 'key' | 'title' | 'unit' | 'tone'>> = [
  { key: 'overdue', title: '逾期未到齐', unit: '项', tone: 'danger' },
  { key: 'due_today', title: '今天应到', unit: '项', tone: 'warning' },
  { key: 'unstarted', title: 'BOM 已确认未下单', unit: '张任务' },
  { key: 'shortage', title: '待采购物料', unit: '项' },
  { key: 'near_due', title: '临期未到齐', unit: '项' }
];
const followItems: Array<{ key: PurchaseFollowKey; title: string }> = [
  { key: 'late_for_use', title: '交期晚于用料日' },
  { key: 'missing_due', title: '交期待补' },
  { key: 'bom_changed', title: 'BOM 变更待核对' }
];

const auth = useAuthStore();
const {
  data: summary,
  error,
  retry
} = useRequest([() => auth.identityGeneration], getPurchaseWorkbench, '加载采购工作台');
const selected = ref<{ key: PurchaseWorkbenchCategory; title: string } | null>(null);
watch(
  () => auth.identityGeneration,
  () => {
    selected.value = null;
  }
);

const reasonOf = (key: PurchaseWorkbenchCategory) => summary.value?.availability_reasons[key];
const todos = computed(() =>
  todoItems.map(item => ({ ...item, count: summary.value?.counts[item.key], tip: reasonOf(item.key) }))
);
const follow = computed(() =>
  followItems.map(item => ({
    ...item,
    unit: '项',
    count: summary.value?.counts[item.key],
    tip: reasonOf(item.key) || (item.key === 'late_for_use' ? '对照排产材料入库日' : undefined)
  }))
);
const followNote = computed(() => {
  const missing = summary.value?.missing_use_date_count;
  return reasonOf('late_for_use') || (missing ? `${missing} 项缺少排产材料入库日` : '');
});

function openItems(key: PurchaseWorkbenchCategory) {
  const title = [...todoItems, ...followItems].find(item => item.key === key)?.title ?? '';
  selected.value = { key, title };
}
</script>

<template>
  <WorkbenchFrame title="采购工作台" :date="summary?.as_of" :loading="!summary" :error="error" @retry="retry">
    <template v-if="summary">
      <TodoStrip title="我的待办" :items="todos" :note="summary.availability_reasons.shortage" @select="openItems" />
      <SpendOverview :as-of="summary.as_of" />
      <ItemsDialog
        v-if="selected"
        :key="selected.key"
        :category="selected.key"
        :title="selected.title"
        @close="selected = null"
      />
    </template>
    <template #rail>
      <FollowList title="其他跟进" :items="follow" :note="followNote" @select="openItems" />
      <MessagePanel />
    </template>
  </WorkbenchFrame>
</template>
