<script setup lang="ts">
import { formatQuantity } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { FinishedOverviewClosedOrder, FinishedOverviewOrder } from '@/types/finishedOverview';
import OrderCard from './order-card.vue';
import PieceCount from './piece-count.vue';

const visible = defineModel<boolean>({ required: true });
defineProps<{
  orders: FinishedOverviewOrder[];
  closedOrders: FinishedOverviewClosedOrder[];
  today: string;
  canOutbound: boolean;
}>();
const emit = defineEmits<{
  detail: [order: FinishedOverviewOrder];
  outbound: [order: FinishedOverviewOrder];
  editLegacy: [order: FinishedOverviewClosedOrder];
}>();
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    :title="`做完没出的旧单，共 ${formatQuantity(orders.length)} 单`"
    :width="620"
    :min-width="260"
    destroy-on-close
  >
    <details v-if="closedOrders.length" class="old-closed">
      <summary>不再出的，共 {{ formatQuantity(closedOrders.length) }} 单</summary>
      <div v-for="row in closedOrders" :key="row.legacy_id" class="old-closed-row">
        <div>
          <b>{{ row.products || row.number }}</b>
          <span v-if="row.products">{{ row.number }}</span>
          <p>
            <span>
              订了
              <PieceCount :value="row.ordered" />
            </span>
            <span>
              已出
              <PieceCount :value="row.shipped" />
            </span>
            <span>
              在库
              <PieceCount :value="row.stock" />
            </span>
          </p>
        </div>
        <button type="button" @click="emit('editLegacy', row)">改日期</button>
      </div>
    </details>
    <div v-if="orders.length" class="old-cards">
      <OrderCard
        v-for="order in orders"
        :key="order.key"
        :order="order"
        :today="today"
        :can-outbound="canOutbound"
        @detail="emit('detail', $event)"
        @outbound="emit('outbound', $event)"
      />
    </div>
    <p v-else>没有做完没出的旧单</p>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.old-closed {
  margin-bottom: 12px;
  color: var(--erp-color-text-muted);
  overflow-wrap: anywhere;

  summary {
    padding: 6px 0;
    cursor: pointer;
    font-weight: 600;
  }

  b {
    color: var(--erp-color-text-primary);
  }

  button {
    min-height: 32px;
    color: var(--erp-color-info);
    font-weight: 600;

    &:hover {
      text-decoration: underline;
    }
  }
}

.old-closed-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  padding: 8px 0;
  border-bottom: 1px solid var(--erp-color-border);

  p {
    display: flex;
    flex-wrap: wrap;
    column-gap: 1em;
    white-space: nowrap;
  }
}

.old-cards {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 8px;
  padding: 12px;
  border-radius: 14px;
  background: var(--erp-color-page);
}
</style>
