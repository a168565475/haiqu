<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import { useElementSize } from '@vueuse/core';
import { useAuthStore } from '@/stores/auth';
import PageState from '@/components/page/page-state.vue';
import type { FinishedOverviewOrder, FinishedPeriodKey } from '@/types/finishedOverview';
import ClosedOrders from './modules/closed-orders.vue';
import DispatchSummary from './modules/dispatch-summary.vue';
import LegacyOrderDialog from './modules/legacy-order-dialog.vue';
import OrderTable from './modules/order-table.vue';
import PeriodStrip from './modules/period-strip.vue';
import ShippedSection from './modules/shipped-section.vue';
import StockSection from './modules/stock-section.vue';
import { overviewOutboundQuery, useFinishedOverview } from './use-finished-overview';

defineSlots<{ actions?: () => unknown; tabs?: () => unknown }>();

const router = useRouter();
const auth = useAuthStore();
const legacyDialog = ref<InstanceType<typeof LegacyOrderDialog>>();

const canOutbound = computed(
  () => auth.user?.is_superuser === true || auth.hasPermission('inventory.add_finishedgoodsoutbound')
);
const canEditLegacy = computed(
  () => auth.user?.is_superuser === true || auth.hasPermission('inventory.confirm_finishedgoodsreceipt')
);

const { data, error, retry, refresh, selectedPeriod, periods, currentPeriod, periodOrders } = useFinishedOverview();
const scroller = ref<HTMLElement>();
const rail = ref<HTMLElement>();
const { height: railHeight } = useElementSize(rail);

function choosePeriod(period: FinishedPeriodKey) {
  selectedPeriod.value = period;
  if (scroller.value) scroller.value.scrollTop = 0;
}

function openOutbound(order: FinishedOverviewOrder) {
  if (!canOutbound.value || order.stock <= 0) return;
  const query = overviewOutboundQuery(order);
  if (query) router.push({ name: 'finished-goods-outbound-new', query });
}

function openOutboundDetail(outboundId: string) {
  router.push({ name: 'finished-goods-outbound-detail', params: { outboundId } });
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
        <div
          v-if="data"
          ref="scroller"
          class="overview-scroll h-full overflow-auto"
          :style="{ '--period-height': `${railHeight}px` }"
        >
          <DispatchSummary v-if="currentPeriod" :period="currentPeriod" :stock="data.stock" />
          <div ref="rail" class="period-rail">
            <PeriodStrip :model-value="selectedPeriod" :periods="periods" @update:model-value="choosePeriod" />
          </div>
          <section class="plan" aria-label="按日期看要出的单">
            <OrderTable
              :key="selectedPeriod"
              :period="selectedPeriod"
              :today="data.as_of"
              :orders="periodOrders"
              :can-outbound="canOutbound"
              :can-edit-legacy="canEditLegacy"
              @outbound="openOutbound"
              @edit-legacy="legacyDialog?.open($event)"
            />
            <ClosedOrders
              v-if="canEditLegacy && data.closed_orders?.length"
              :orders="data.closed_orders"
              @edit-legacy="legacyDialog?.open($event)"
            />
          </section>

          <StockSection :stock="data.stock" :old-stock="data.old_stock" />

          <ShippedSection v-if="data.shipped" :shipped="data.shipped" @open-outbound="openOutboundDetail" />
        </div>
      </PageState>
    </div>

    <LegacyOrderDialog ref="legacyDialog" @saved="refresh" />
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
  --gutter: clamp(16px, 1.6cqi, 28px);

  container-type: inline-size;
  scroll-padding-block: 8px;
  font-variant-numeric: tabular-nums;
}

@container (min-width: 801px) {
  .period-rail {
    position: sticky;
    top: 0;
    z-index: 3;
  }

  .overview-scroll :deep(button) {
    scroll-margin-top: calc(var(--period-height) + 36px);
  }
}

.plan {
  margin-bottom: 14px;
  border: 1px solid var(--erp-color-border);
  border-top: 0;
  border-radius: 0 0 var(--erp-radius-surface) var(--erp-radius-surface);
  background: var(--erp-color-surface);
}
</style>
