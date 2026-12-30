<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import { Plus } from '@element-plus/icons-vue';
import { fetchBizWorkbench } from '@/api/businessPurchasing';
import { onPageReturn } from '@/composables/usePageActive';
import { formatAmount } from '@/utils/format';
import { useAuthStore } from '@/stores/auth';
import PageState from '@/components/page/page-state.vue';
import OptionSwitch from '@/views/workbench/components/option-switch.vue';
import { useRequest } from '@/views/workbench/components/use-request';
import { useBizAccess } from '../shared/biz-access';
import { yuan } from '../shared/payment-status';
import OrderBoard from './modules/order-board.vue';
import SpendPanels from './modules/spend-panels.vue';

const VIEWS = [
  { value: 'orders', label: '订单进度' },
  { value: 'spend', label: '签约金额' }
] as const;
const router = useRouter();
const auth = useAuthStore();
const can = useBizAccess();
const view = ref<'orders' | 'spend'>('orders');
const {
  data: summary,
  error,
  retry,
  refresh
} = useRequest([() => auth.identityGeneration], fetchBizWorkbench, '加载采购工作台');
onPageReturn(refresh);

/** 不在订单这条线上、但也等着人办的钱；没有就不写 */
const money = computed(() => {
  if (!summary.value) return [];
  const { payments, refunds } = summary.value;
  return [
    { label: '付款等审批', ...payments.pending, to: { name: 'biz-payments', query: { status: 'PENDING' } } },
    { label: '批了等付款', ...payments.approved, to: { name: 'biz-payments', query: { status: 'APPROVED' } } },
    { label: '样品费该退', ...refunds, to: { name: 'biz-samples', query: { refund: 'WAITING' } } }
  ].filter(row => row.count);
});
</script>

<template>
  <PageState :loading="!summary" :error="error" error-title="采购工作台加载失败" @retry="retry">
    <section v-if="summary" class="biz-workbench h-full flex-col" aria-label="采购工作台">
      <header class="mb-12px flex shrink-0 flex-wrap items-center gap-x-16px gap-y-8px">
        <h1 class="text-20px font-600 leading-28px">采购工作台</h1>
        <OptionSwitch v-model="view" label="看什么" :options="VIEWS" />
        <p>进行中 {{ summary.active.count }} 张，合计 {{ formatAmount(summary.active.amount, '¥') }}</p>
        <span v-if="summary.scope !== 'ALL'" class="text-secondary">
          {{ summary.scope === 'TEAM' ? '只算你和你团队的订单' : '只算你经手的订单' }}
        </span>
        <RouterLink v-for="row in money" :key="row.label" class="money" :to="row.to">
          {{ row.label }} {{ row.count }} 笔，{{ yuan(row.amount) }}
        </RouterLink>
        <ElButton
          v-if="can('change_bizorder')"
          class="ml-auto"
          type="primary"
          :icon="Plus"
          @click="router.push({ name: 'biz-order-create' })"
        >
          新建订单
        </ElButton>
      </header>
      <OrderBoard v-if="view === 'orders'" class="min-h-0" :orders="summary.orders" :today="summary.as_of" />
      <SpendPanels v-else :summary="summary" />
    </section>
  </PageState>
</template>

<style scoped lang="scss">
.biz-workbench {
  container-type: inline-size;
}

.money {
  color: var(--erp-color-selected-text);

  &:hover {
    text-decoration: underline;
  }
}
</style>
