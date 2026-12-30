<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import { useAuthStore } from '@/stores/auth';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import PageState from '@/components/page/page-state.vue';
import type { FinishedOverviewOrder } from '@/types/finishedOverview';
import { columnLabels } from './board';
import DispatchSummary from './modules/dispatch-summary.vue';
import LegacyOrderDialog from './modules/legacy-order-dialog.vue';
import OldOrdersDialog from './modules/old-orders-dialog.vue';
import OrderColumn from './modules/order-column.vue';
import OrderDetail from './modules/order-detail.vue';
import OverviewPanels from './modules/overview-panels.vue';
import { overviewOutboundQuery, useFinishedOverview } from './use-finished-overview';

defineSlots<{ actions?: () => unknown; tabs?: () => unknown }>();

const router = useRouter();
const auth = useAuthStore();
const legacyDialog = ref<InstanceType<typeof LegacyOrderDialog>>();
const showOldOrders = ref(false);
const selectedKey = ref<string | null>(null);

const canOutbound = computed(
  () => auth.user?.is_superuser === true || auth.hasPermission('inventory.add_finishedgoodsoutbound')
);
const canEditLegacy = computed(
  () => auth.user?.is_superuser === true || auth.hasPermission('inventory.confirm_finishedgoodsreceipt')
);

const { data, error, retry, refresh, groups } = useFinishedOverview();
const selected = computed(() => data.value?.orders.find(order => order.key === selectedKey.value));

function openDetail(order: FinishedOverviewOrder) {
  selectedKey.value = order.key;
}

function openOutbound(order: FinishedOverviewOrder) {
  if (!canOutbound.value || order.ready <= 0 || order.stock <= 0) return;
  const query = overviewOutboundQuery(order);
  if (!query) return;
  showOldOrders.value = false;
  router.push({ name: 'finished-goods-outbound-new', query });
}

function openOutboundDetail(outboundId: string) {
  router.push({ name: 'finished-goods-outbound-detail', params: { outboundId } });
}

function onLegacySaved() {
  selectedKey.value = null;
  refresh();
}

defineExpose({ refresh });
</script>

<template>
  <section class="finished-overview h-full min-h-0 flex-col" aria-label="成品汇总">
    <header class="overview-header shrink-0">
      <div class="overview-title-row flex-wrap items-center gap-12px">
        <h1 class="text-20px font-600 leading-28px">成品汇总</h1>
        <div class="overview-actions ml-auto flex-wrap gap-12px"><slot name="actions" /></div>
      </div>
      <slot name="tabs" />
    </header>

    <div class="min-h-0 flex-1">
      <PageState :loading="!data && !error" :error="error" error-title="成品概况加载失败" @retry="retry">
        <div v-if="data" class="overview-scroll">
          <DispatchSummary :groups="groups" :stock="data.stock" />
          <div class="board-columns">
            <OrderColumn
              v-for="(label, kind) in columnLabels"
              :key="label"
              :kind="kind"
              :orders="groups[kind]"
              :later="kind === 'week' ? groups.later : undefined"
              :today="data.as_of"
              :can-outbound="canOutbound"
              @detail="openDetail"
              @outbound="openOutbound"
            />
          </div>

          <OverviewPanels
            :data="data"
            :leftover-count="groups.leftover.length"
            @open-old="showOldOrders = true"
            @open-outbound="openOutboundDetail"
          />

          <OldOrdersDialog
            v-model="showOldOrders"
            :orders="groups.leftover"
            :closed-orders="canEditLegacy ? data.closed_orders : []"
            :today="data.as_of"
            :can-outbound="canOutbound"
            @detail="openDetail"
            @outbound="openOutbound"
            @edit-legacy="legacyDialog?.open($event)"
          />
          <AppWindowDialog
            :model-value="Boolean(selected)"
            title="订单明细"
            :width="620"
            :min-width="260"
            destroy-on-close
            @update:model-value="selectedKey = null"
          >
            <OrderDetail
              v-if="selected"
              :order="selected"
              :can-edit-legacy="canEditLegacy"
              @edit-legacy="legacyDialog?.open($event)"
            />
          </AppWindowDialog>
        </div>
      </PageState>
    </div>

    <LegacyOrderDialog ref="legacyDialog" @saved="onLegacySaved" />
  </section>
</template>

<style scoped lang="scss">
.overview-header {
  display: grid;
  gap: 8px;
  padding-bottom: 10px;
}

.overview-title-row,
.overview-actions {
  display: flex;
}

.overview-scroll {
  container-type: inline-size;
  height: 100%;
  overflow-y: auto;
  padding-bottom: 16px;
  scroll-padding-block: 8px;
  color: var(--erp-color-text-primary);
  font-size: 14px;
  line-height: 1.45;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}

.board-columns {
  display: grid;
  gap: 16px;
  grid-template-columns: minmax(0, 1.3fr) repeat(2, minmax(0, 1fr));
  align-items: start;
  margin-bottom: 16px;
}

@container (width < 1000px) {
  .board-columns {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .board-columns > :first-child {
    grid-column: 1 / -1;
  }
}

@container (width < 680px) {
  .board-columns {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
