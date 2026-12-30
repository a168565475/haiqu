<script setup lang="ts">
import { computed } from 'vue';
import type { FinishedOverviewOrder } from '@/types/finishedOverview';
import { boardDay, summarizeZones } from '../board';
import { overviewOutboundQuery } from '../use-finished-overview';
import PieceCount from './piece-count.vue';

const props = defineProps<{ order: FinishedOverviewOrder; today: string; canOutbound: boolean }>();
const emit = defineEmits<{ detail: [order: FinishedOverviewOrder]; outbound: [order: FinishedOverviewOrder] }>();

const ready = computed(() => props.order.ready > 0);
const overdue = computed(() => props.order.period === 'late');
const date = computed(() => boardDay(props.order.ship_date, props.today, overdue.value ? '该出' : '要出'));
const floors = computed(() => summarizeZones(props.order.places));
const showOutbound = computed(
  () => props.canOutbound && ready.value && props.order.stock > 0 && Boolean(overviewOutboundQuery(props.order))
);
</script>

<template>
  <article class="order-card" :class="{ 'order-ready': ready }">
    <button type="button" class="card-detail" aria-haspopup="dialog" @click="emit('detail', order)">
      <span class="card-heading">
        <span v-if="order.products" class="card-name card-product" :title="order.products">{{ order.products }}</span>
        <span v-else class="card-name">{{ order.number }}</span>
        <PieceCount class="card-amount" :prefix="ready ? '能出' : '缺'" :value="ready ? order.ready : order.need" />
      </span>
      <span class="card-caption">
        <span class="card-identity">
          <span v-if="order.products">{{ order.number }}</span>
          <span v-if="ready" :class="{ 'card-overdue': overdue }">{{ date }}</span>
        </span>
        <span v-if="!ready" :class="{ 'card-overdue': overdue }">{{ date }}</span>
        <PieceCount v-else-if="order.short" prefix="还差" :value="order.short" />
        <span v-else>全部能出</span>
      </span>
      <span v-if="ready" class="card-floors" :class="{ 'with-outbound': showOutbound }">
        <span v-for="floor in floors" :key="floor.zone" class="card-floor">
          {{ floor.zone }}
          <PieceCount :value="floor.quantity" />
        </span>
      </span>
    </button>
    <button v-if="showOutbound" type="button" class="card-outbound" @click="emit('outbound', order)">出库</button>
  </article>
</template>

<style scoped lang="scss">
.order-card {
  container-type: inline-size;
  position: relative;
  min-width: 0;
  color: var(--erp-color-text-primary);
  font-size: 14px;
  line-height: 1.45;
  font-variant-numeric: tabular-nums;
}

.card-detail {
  display: block;
  width: 100%;
  padding: 13px 16px;
  border-radius: 10px;
  background: var(--erp-color-surface);
  text-align: left;

  &:hover {
    background: var(--erp-color-hover);
  }
}

.card-heading,
.card-caption {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  white-space: nowrap;
}

.card-name {
  font-size: 15px;
  font-weight: 600;
}

.card-product {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.card-caption {
  color: var(--erp-color-text-muted);
  font-size: 13px;
}

.card-identity {
  display: flex;
  align-items: baseline;
  gap: 1em;
}

.card-overdue {
  color: var(--erp-color-danger);
  font-weight: 600;
}

.card-amount {
  flex: none;
  font-size: 19px;
  font-weight: 700;
  letter-spacing: -0.01em;
}

.order-ready {
  .card-name {
    font-size: 16px;
  }

  .card-amount {
    color: var(--erp-color-success);
    font-size: 26px;
    line-height: 1.15;
  }
}

.card-floors {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 9px;

  &.with-outbound {
    min-height: 32px;
    padding-right: 72px;
  }
}

.card-floor {
  display: inline-flex;
  max-width: 100%;
  align-items: baseline;
  gap: 9px;
  padding: 5px 11px;
  border-radius: 7px;
  background: var(--erp-color-info-soft);
  color: var(--erp-color-info);
  font-size: 13px;
  white-space: nowrap;

  .piece-count {
    font-size: 16px;
    font-weight: 700;
  }
}

@container (width < 418px) {
  .card-identity,
  .card-floors {
    gap: 6px;
  }

  .card-floor {
    gap: 4px;
    padding-inline: 4px;
    font-size: 12px;

    .piece-count {
      font-size: 14px;
    }
  }
}

.card-outbound {
  position: absolute;
  right: 16px;
  bottom: 13px;
  height: 32px;
  padding: 0 18px;
  border-radius: 8px;
  background: var(--erp-color-success);
  color: var(--erp-color-surface);
  font-weight: 600;

  &:hover {
    text-decoration: underline;
  }
}
</style>
