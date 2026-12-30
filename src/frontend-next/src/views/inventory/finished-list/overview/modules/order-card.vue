<script setup lang="ts">
import { computed } from 'vue';
import { formatQuantity } from '@/utils/format';
import type { FinishedOverviewOrder } from '@/types/finishedOverview';
import { boardDay, summarizeZones } from '../board';
import { overviewOutboundQuery } from '../use-finished-overview';

const props = defineProps<{ order: FinishedOverviewOrder; today: string; canOutbound: boolean }>();
const emit = defineEmits<{ detail: [order: FinishedOverviewOrder]; outbound: [order: FinishedOverviewOrder] }>();

const ready = computed(() => props.order.ready > 0);
const amount = computed(() => formatQuantity(ready.value ? props.order.ready : props.order.need));
const date = computed(() => boardDay(props.order.ship_date, props.today));
const floors = computed(() => summarizeZones(props.order.places));
const showOutbound = computed(
  () => props.canOutbound && ready.value && props.order.stock > 0 && Boolean(overviewOutboundQuery(props.order))
);
</script>

<template>
  <article class="order-card" :class="{ 'order-ready': ready }">
    <button type="button" class="card-detail" aria-haspopup="dialog" @click="emit('detail', order)">
      <span class="card-heading">
        <span class="card-identity">
          <span class="card-name" :title="order.products || order.number">{{ order.products || order.number }}</span>
          <span v-if="order.products || ready" class="card-caption">
            <span v-if="order.products">{{ order.number }}</span>
            <span v-if="ready" :class="{ 'card-overdue': order.period === 'late' }">{{ date }}</span>
          </span>
        </span>
        <span class="card-amount">
          <b :aria-label="`${ready ? '能出' : '还要出'} ${amount}`">{{ amount }}</b>
          <span v-if="ready" class="card-caption">
            {{ order.short ? `还差 ${formatQuantity(order.short)}` : '全部能出' }}
          </span>
          <span v-else class="card-caption">{{ date }}</span>
        </span>
      </span>
      <span v-if="ready" class="card-floors" :class="{ 'with-outbound': showOutbound }">
        <span v-for="floor in floors" :key="floor.zone" class="card-floor">
          {{ floor.zone }}
          <b>{{ formatQuantity(floor.quantity) }}</b>
        </span>
      </span>
    </button>
    <button v-if="showOutbound" type="button" class="card-outbound" @click="emit('outbound', order)">出库</button>
  </article>
</template>

<style scoped lang="scss">
.order-card {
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

.card-heading {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}

.card-identity {
  min-width: 0;
}

.card-name {
  display: block;
  overflow: hidden;
  font-size: 15px;
  font-weight: 600;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.card-caption {
  display: flex;
  flex-wrap: wrap;
  column-gap: 1em;
  color: var(--erp-color-text-muted);
  font-size: 13px;
  overflow-wrap: anywhere;
}

.card-overdue {
  color: var(--erp-color-danger);
  font-weight: 600;
}

.card-amount {
  flex: none;
  max-width: 62%;
  padding-left: 10px;
  text-align: right;
  overflow-wrap: anywhere;

  b {
    font-size: 19px;
    letter-spacing: -0.01em;
  }

  .card-caption {
    justify-content: flex-end;
  }
}

.order-ready {
  .card-name {
    font-size: 16px;
  }

  .card-amount {
    padding-left: 12px;

    b {
      color: var(--erp-color-success);
      font-size: 26px;
      line-height: 1.15;
    }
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
  overflow-wrap: anywhere;

  b {
    font-size: 16px;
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
