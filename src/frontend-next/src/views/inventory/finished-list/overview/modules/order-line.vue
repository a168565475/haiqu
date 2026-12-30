<script setup lang="ts">
import { ref } from 'vue';
import { formatQuantity } from '@/utils/format';
import type { FinishedOverviewOrder } from '@/types/finishedOverview';
import OrderFloors from './order-floors.vue';
import OrderPlacesDetail from './order-places-detail.vue';

defineProps<{
  order: FinishedOverviewOrder;
  floorColumns: string[];
  outbound: boolean;
  editable: boolean;
}>();
const emit = defineEmits<{ outbound: []; editLegacy: [] }>();
const expanded = ref(false);
</script>

<template>
  <article class="item">
    <div class="line" :class="{ 'is-open': expanded }">
      <button type="button" class="order-row" :aria-expanded="expanded" @click="expanded = !expanded">
        <span class="identity">
          <span class="name">
            <b>{{ order.number }}</b>
            <span>{{ order.products || '—' }}</span>
          </span>
          <span class="history">
            <span>订了 {{ formatQuantity(order.ordered) }}</span>
            <span>已出 {{ formatQuantity(order.shipped) }}</span>
            <span>能出 {{ formatQuantity(order.ready) }}</span>
          </span>
        </span>
        <span class="amount">
          <small>还要出</small>
          {{ formatQuantity(order.need) }}
        </span>
        <span class="amount">
          <small>在库</small>
          {{ formatQuantity(order.stock) }}
        </span>
        <span class="amount" :class="{ shortage: order.short > 0 }">
          <small>还差</small>
          {{ formatQuantity(order.short) }}
        </span>
        <OrderFloors :places="order.places" :columns="floorColumns" />
      </button>
      <div v-if="outbound || editable" class="ops">
        <button v-if="outbound" type="button" class="outbound" @click="emit('outbound')">出库</button>
        <button v-if="editable" type="button" @click="emit('editLegacy')">改日期</button>
      </div>
    </div>
    <OrderPlacesDetail v-if="expanded" :order="order" />
  </article>
</template>

<style scoped lang="scss">
.item + .item {
  border-top: 1px solid var(--erp-color-border-subtle);
}

.line {
  display: grid;
  grid-template-columns: minmax(0, 1fr) var(--actions);
  align-items: center;

  &:hover {
    background: var(--erp-color-hover);
  }

  &.is-open {
    background: var(--erp-color-selected);
  }
}

.order-row {
  display: grid;
  grid-template-columns: var(--columns);
  align-items: center;
  min-width: 0;
  padding: 8px 0;
  font-variant-numeric: tabular-nums;
  text-align: left;
  overflow-wrap: anywhere;

  &:focus-visible {
    z-index: 1;
  }
}

.name {
  position: relative;
  padding: 0 8px 0 20px;

  &::before {
    position: absolute;
    top: 7px;
    left: 4px;
    width: 7px;
    height: 7px;
    border-right: 2px solid var(--erp-color-text-secondary);
    border-bottom: 2px solid var(--erp-color-text-secondary);
    content: '';
    transform: rotate(-45deg);
  }
}

.is-open .name::before {
  transform: rotate(45deg);
}

.name,
.history {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0 10px;
}

.name b {
  font-size: 15px;
  font-weight: 600;
  line-height: 22px;
}

.history {
  padding-left: 20px;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 18px;
}

.amount {
  font-size: 15px;
  font-weight: 600;
  text-align: right;
}

.amount small {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}

.shortage {
  color: var(--erp-color-warning);
}

.ops {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 12px;
  color: var(--erp-color-text-secondary);

  button {
    height: 32px;
    white-space: nowrap;

    &:hover {
      text-decoration: underline;
    }
  }

  .outbound {
    color: var(--erp-color-selected-text);
    font-weight: 600;
  }
}

@container (min-width: 631px) and (max-width: 1000px) {
  .identity {
    display: contents;
  }

  .name,
  .amount {
    grid-row: 1;
  }

  .history {
    grid-row: 2;
    grid-column: 1 / 5;
  }
}

@container (max-width: 630px) {
  .line {
    display: block;
  }

  .order-row {
    width: 100%;
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }

  .identity {
    grid-column: 1 / -1;
  }

  .amount {
    padding: 4px 0 4px 20px;
    text-align: left;

    small {
      position: static;
      display: block;
      width: auto;
      height: auto;
      clip-path: none;
      font-size: 12px;
      font-weight: 400;
    }
  }
}
</style>
