<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { Plus } from '@element-plus/icons-vue';
import { fetchBizWorkbench } from '@/api/businessPurchasing';
import { onPageReturn } from '@/composables/usePageActive';
import { formatAmount } from '@/utils/format';
import type { WorkbenchOrder } from '@/types/businessPurchasing';
import { useAuthStore } from '@/stores/auth';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import { useRequest } from '@/views/workbench/components/use-request';
import { longDate, shortDay } from '@/views/workbench/components/workbench-text';
import { useBizAccess } from '../shared/biz-access';
import { yuan } from '../shared/payment-status';
import { daysLeft, deliveryColumns } from './delivery-columns';
import OrderColumn from './modules/order-column.vue';
import SpendPanels from './modules/spend-panels.vue';

const router = useRouter();
const auth = useAuthStore();
const can = useBizAccess();
const {
  data: summary,
  error,
  retry,
  refresh
} = useRequest([() => auth.identityGeneration], fetchBizWorkbench, '加载采购工作台');
onPageReturn(refresh);

const columns = computed(() => (summary.value ? deliveryColumns(summary.value.deliveries, summary.value.as_of) : []));
const draftLink = (row: WorkbenchOrder) => ({
  name: can('change_bizorder') ? 'biz-order-edit' : 'biz-order-detail',
  params: { orderId: row.id }
});
const sampleLink = (row: WorkbenchOrder) => ({ name: 'biz-samples', query: { sample: row.id } });
const payments = computed(() => {
  const rows = summary.value?.payments;
  return rows
    ? [
        { status: 'PENDING', label: '等审批', ...rows.pending },
        { status: 'APPROVED', label: '等付款', ...rows.approved }
      ]
    : [];
});
const waited = (days: number) => (days ? `等了 ${days} 天` : '今天的');
const orders = (query: Record<string, string>) => ({ name: 'biz-orders', query });
</script>

<template>
  <PageState :loading="!summary" :error="error" error-title="采购工作台加载失败" @retry="retry">
    <section v-if="summary" class="biz-workbench h-full overflow-auto" aria-label="采购工作台">
      <header class="mb-12px flex flex-wrap items-center gap-x-16px gap-y-8px">
        <h1 class="text-20px font-600 leading-28px">采购工作台</h1>
        <p>
          进行中 {{ summary.active.count }} 张，合计 {{ formatAmount(summary.active.amount, '¥') }}
          <span v-if="summary.own_only" class="ml-8px text-secondary">只算你经手的订单</span>
        </p>
        <time class="ml-auto text-secondary" :datetime="summary.as_of">{{ longDate(summary.as_of) }}</time>
        <ElButton
          v-if="can('change_bizorder')"
          type="primary"
          :icon="Plus"
          @click="router.push({ name: 'biz-order-create' })"
        >
          新建订单
        </ElButton>
      </header>
      <div class="grid gap-12px">
        <PagePanel title="离交期还有几天" flush>
          <div class="columns is-delivery">
            <OrderColumn
              v-for="column in columns"
              :key="column.key"
              :title="column.title"
              :count="column.rows.length"
              :rows="column.rows"
              :urgent="column.key === 'late'"
            >
              <template #note="{ row }">{{ row.batch ? `${row.batch}/${row.batch_count} 批` : '' }}</template>
              <template #mark="{ row }">{{ daysLeft(row.left) }}</template>
              <template #side="{ row }">{{ row.delivery_on ? shortDay(row.delivery_on) : '' }}</template>
            </OrderColumn>
          </div>
        </PagePanel>
        <PagePanel title="合同要处理的" flush>
          <div class="columns is-contract is-four">
            <OrderColumn
              title="待选供应商"
              :count="summary.no_supplier.count"
              :rows="summary.no_supplier.rows"
              :to="orders({ stage: 'NO_SUPPLIER' })"
            >
              <template #mark="{ row }">{{ waited(row.days) }}</template>
            </OrderColumn>
            <OrderColumn
              title="待盖章"
              :count="summary.unsigned.count"
              :rows="summary.unsigned.rows"
              :to="orders({ stage: 'TO_SIGN' })"
            >
              <template #mark="{ row }">{{ row.note || waited(row.days ?? 0) }}</template>
            </OrderColumn>
            <OrderColumn
              title="待审核"
              :count="summary.reviewing.count"
              :rows="summary.reviewing.rows"
              :to="orders({ stage: 'TO_REVIEW' })"
            >
              <template #mark="{ row }">{{ waited(row.days) }}</template>
            </OrderColumn>
            <OrderColumn
              title="草稿"
              :count="summary.drafts.count"
              :rows="summary.drafts.rows"
              :to="orders({ status: 'DRAFT' })"
              :link="draftLink"
            >
              <template #side="{ row }">{{ shortDay(row.updated_at) }} 改的</template>
            </OrderColumn>
          </div>
        </PagePanel>
        <PagePanel title="钱和发票" flush>
          <div class="columns is-contract">
            <section class="pay-column" aria-label="付款">
              <RouterLink
                v-for="row in payments"
                :key="row.status"
                :to="{ name: 'biz-payments', query: { status: row.status } }"
              >
                <span>{{ row.label }}</span>
                <span class="text-secondary">{{ row.count ? yuan(row.amount) : '' }}</span>
                <b :class="{ 'is-zero': !row.count }">{{ row.count }}</b>
              </RouterLink>
            </section>
            <OrderColumn
              title="出了货，票没收齐"
              :count="summary.uninvoiced.count"
              :rows="summary.uninvoiced.rows"
              :to="orders({ invoice: 'MISSING' })"
            >
              <template #mark="{ row }">{{ row.days ? `出货 ${row.days} 天` : '今天出的' }}</template>
            </OrderColumn>
            <OrderColumn
              title="样品费该退"
              :count="summary.refunds.count"
              :rows="summary.refunds.rows"
              :to="{ name: 'biz-samples', query: { refund: 'WAITING' } }"
              :link="sampleLink"
            >
              <template #mark="{ row }">{{ yuan(row.amount) }}</template>
            </OrderColumn>
          </div>
        </PagePanel>
        <SpendPanels :summary="summary" />
      </div>
    </section>
  </PageState>
</template>

<style scoped lang="scss">
.biz-workbench {
  container-type: inline-size;
}

.columns {
  display: grid;
  overflow: hidden;

  // 每列左边一条竖线，最左边那条藏到外面
  > * {
    margin-left: -1px;
  }

  &.is-delivery {
    grid-template-columns: repeat(6, minmax(0, 1fr));
  }

  &.is-contract {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  &.is-four {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

.pay-column {
  border-left: 1px solid var(--erp-color-border);

  a {
    display: grid;
    align-items: baseline;
    gap: 12px;
    grid-template-columns: minmax(0, 1fr) auto 32px;
    padding: 10px 14px 6px 16px;
    line-height: 24px;

    &:hover {
      background: var(--erp-color-hover);
    }
  }

  b {
    font-size: 20px;
    font-weight: 600;
    text-align: right;
  }

  .is-zero {
    color: var(--erp-color-text-muted);
    font-weight: 400;
  }
}

@container (max-width: 1000px) {
  .columns.is-delivery {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@container (max-width: 640px) {
  .columns.is-delivery,
  .columns.is-contract {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
