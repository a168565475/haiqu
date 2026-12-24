<script setup lang="ts">
import { computed, onDeactivated, ref, watch } from 'vue';
import { getPurchaseWorkbench } from '@/api/purchaseWorkbench';
import { onPageReturn } from '@/composables/usePageActive';
import { useAuthStore } from '@/stores/auth';
import type { PurchaseFollowKey, PurchaseTodoKey, PurchaseWorkbenchCategory } from '@/types/purchaseWorkbench';
import FollowList from '../components/follow-list.vue';
import MessagePanel from '../components/message-panel.vue';
import { useRequest } from '../components/use-request';
import WorkbenchFrame from '../components/workbench-frame.vue';
import ActFirst from './modules/act-first.vue';
import ItemsDialog from './modules/items-dialog.vue';
import PurchaseFlow from './modules/purchase-flow.vue';
import SpendOverview from './modules/spend-overview.vue';
import { supplierLabel } from './purchase-flow';

const titles: Record<PurchaseTodoKey, string> = {
  overdue: '逾期未到齐',
  due_today: '今天应到',
  unstarted: 'BOM 已确认未下单',
  shortage: '待采购物料',
  near_due: '临期未到齐'
};
type FollowKey = PurchaseFollowKey | 'shortage';
const followItems: Array<{ key: FollowKey; title: string }> = [
  { key: 'shortage', title: titles.shortage },
  { key: 'late_for_use', title: '交期晚于用料日' },
  { key: 'missing_due', title: '交期待补' },
  { key: 'bom_changed', title: 'BOM 变更待核对' }
];

const auth = useAuthStore();
const {
  data: summary,
  error,
  retry,
  refresh
} = useRequest([() => auth.identityGeneration], getPurchaseWorkbench, '加载采购工作台');
const selected = ref<{ key: PurchaseWorkbenchCategory; title: string; supplier?: string } | null>(null);
watch(
  () => auth.identityGeneration,
  () => {
    selected.value = null;
  }
);

// 去下单、催货再回来：数字要是新的
onPageReturn(refresh);
onDeactivated(() => {
  selected.value = null;
});

const reasonOf = (key: PurchaseWorkbenchCategory) => summary.value?.availability_reasons[key];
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
  const useDate = reasonOf('late_for_use') || (missing ? `${missing} 项缺少排产材料入库日` : '');
  return [reasonOf('shortage'), useDate].filter(Boolean).join('；');
});

function openItems(key: PurchaseWorkbenchCategory) {
  const title = followItems.find(item => item.key === key)?.title ?? titles[key as PurchaseTodoKey];
  selected.value = { key, title };
}
function openSupplier(name: string) {
  selected.value = { key: 'overdue', title: `${supplierLabel(name)} · 逾期未到齐`, supplier: name };
}
</script>

<template>
  <WorkbenchFrame title="采购工作台" :date="summary?.as_of" :loading="!summary" :error="error" @retry="retry">
    <template #heading>
      <p v-if="summary" class="headline text-15px">
        <span v-if="summary.counts.overdue" class="text-danger">
          有
          <b class="font-600">{{ summary.counts.overdue }}</b>
          项材料逾期没到齐
        </span>
        <template v-else>没有逾期没到齐的材料</template>
        <template v-if="summary.counts.unstarted">，{{ summary.counts.unstarted }} 张任务还没下单</template>
      </p>
    </template>
    <template v-if="summary">
      <PurchaseFlow :summary="summary" @select="openItems" />
      <ActFirst :summary="summary" @supplier="openSupplier" @tasks="openItems('unstarted')" />
      <SpendOverview :as-of="summary.as_of" />
      <ItemsDialog
        v-if="selected"
        :key="selected.key + (selected.supplier ?? '')"
        :category="selected.key"
        :title="selected.title"
        :supplier="selected.supplier"
        @close="selected = null"
      />
    </template>
    <template #rail>
      <FollowList title="其他跟进" :items="follow" :note="followNote" @select="openItems" />
      <MessagePanel />
    </template>
  </WorkbenchFrame>
</template>
