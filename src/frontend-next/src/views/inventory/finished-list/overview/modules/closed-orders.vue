<script setup lang="ts">
import { ref } from 'vue';
import { formatQuantity } from '@/utils/format';
import type { FinishedOverviewClosedOrder } from '@/types/finishedOverview';

defineProps<{ orders: FinishedOverviewClosedOrder[] }>();
const emit = defineEmits<{ editLegacy: [order: FinishedOverviewClosedOrder] }>();
const expanded = ref(false);
</script>

<template>
  <div class="closed-orders">
    <button type="button" class="closed-orders-toggle" :aria-expanded="expanded" @click="expanded = !expanded">
      不再出的 {{ formatQuantity(orders.length) }} 张
    </button>
    <ul v-if="expanded">
      <li v-for="order in orders" :key="order.legacy_id">
        <div>
          <div class="closed-order-name">
            <b>{{ order.number }}</b>
            <span>{{ order.products || '—' }}</span>
          </div>
          <div class="closed-order-counts">
            <span>订了 {{ formatQuantity(order.ordered) }}</span>
            <span>已出 {{ formatQuantity(order.shipped) }}</span>
            <span>在库 {{ formatQuantity(order.stock) }}</span>
          </div>
        </div>
        <button type="button" @click="emit('editLegacy', order)">改日期</button>
      </li>
    </ul>
  </div>
</template>

<style scoped lang="scss">
.closed-orders {
  padding: 0 var(--gutter);
  border-top: 1px solid var(--erp-color-border-subtle);
}

button {
  min-height: 32px;
  color: var(--erp-color-text-secondary);

  &:hover {
    text-decoration: underline;
  }
}

.closed-orders-toggle {
  display: flex;
  align-items: center;
  gap: 9px;
  min-height: 40px;
  padding-left: 4px;

  &::before {
    width: 7px;
    height: 7px;
    border-right: 2px solid currentColor;
    border-bottom: 2px solid currentColor;
    content: '';
    transform: rotate(-45deg);
  }

  &[aria-expanded='true']::before {
    transform: rotate(45deg);
  }
}

li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  padding: 8px 0 8px 20px;
  border-top: 1px solid var(--erp-color-border-subtle);
  overflow-wrap: anywhere;

  &:hover {
    background: var(--erp-color-hover);
  }
}

.closed-order-name,
.closed-order-counts {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 0 10px;
}

.closed-order-name b {
  font-size: 15px;
  font-weight: 600;
  line-height: 22px;
}

.closed-order-counts {
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 18px;
}
</style>
