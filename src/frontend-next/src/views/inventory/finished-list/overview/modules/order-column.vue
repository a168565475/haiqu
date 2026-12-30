<script setup lang="ts">
import { computed, ref } from 'vue';
import { formatQuantity } from '@/utils/format';
import type { FinishedOverviewOrder } from '@/types/finishedOverview';
import { columnLabels } from '../board';
import type { BoardColumn } from '../board';
import OrderCard from './order-card.vue';

const props = defineProps<{
  kind: BoardColumn;
  orders: FinishedOverviewOrder[];
  later?: FinishedOverviewOrder[];
  today: string;
  canOutbound: boolean;
}>();
const emit = defineEmits<{ detail: [order: FinishedOverviewOrder]; outbound: [order: FinishedOverviewOrder] }>();
const expanded = ref(false);
const showLater = ref(false);
const limit = computed(() => (props.kind === 'ready' ? 5 : 8));
const visible = computed(() => (expanded.value ? props.orders : props.orders.slice(0, limit.value)));
</script>

<template>
  <section class="board-column" :class="`column-${kind}`" :aria-label="columnLabels[kind]">
    <header>
      <h2>{{ columnLabels[kind] }}</h2>
      <b>共 {{ formatQuantity(orders.length) }} 单</b>
    </header>
    <div v-if="orders.length" class="column-cards">
      <OrderCard
        v-for="order in visible"
        :key="order.key"
        :order="order"
        :today="today"
        :can-outbound="canOutbound"
        @detail="emit('detail', $event)"
        @outbound="emit('outbound', $event)"
      />
    </div>
    <p v-else class="column-empty">没有</p>
    <button
      v-if="orders.length > limit"
      type="button"
      class="column-more"
      :aria-expanded="expanded"
      @click="expanded = !expanded"
    >
      {{ expanded ? '收起' : `还有 ${formatQuantity(orders.length - limit)} 单` }}
    </button>
    <template v-if="later?.length">
      <button type="button" class="column-later" :aria-expanded="showLater" @click="showLater = !showLater">
        {{ showLater ? '收起' : '' }}以后要出，共 {{ formatQuantity(later.length) }} 单
      </button>
      <div v-if="showLater" class="column-cards later-cards">
        <OrderCard
          v-for="order in later"
          :key="order.key"
          :order="order"
          :today="today"
          :can-outbound="false"
          @detail="emit('detail', $event)"
        />
      </div>
    </template>
  </section>
</template>

<style scoped lang="scss">
.board-column {
  min-width: 0;
  padding: 14px;
  border-radius: 14px;

  header {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    padding: 2px 4px 12px;
    white-space: nowrap;

    h2 {
      font-size: 17px;
      font-weight: 600;
    }

    b {
      font-size: 16px;
      letter-spacing: -0.01em;
    }
  }
}

.column-ready {
  background: var(--erp-color-success-soft);
  color: var(--erp-color-success);
}

.column-week {
  background: var(--erp-color-warning-soft);
  color: var(--erp-color-warning);
}

.column-late {
  background: var(--erp-color-danger-soft);
  color: var(--erp-color-danger);
}

.column-cards {
  display: grid;
  gap: 8px;
}

.later-cards {
  margin-top: 8px;
}

.column-empty {
  padding: 13px 0;
  color: var(--erp-color-text-muted);
  text-align: center;
}

.column-more,
.column-later {
  width: 100%;
  padding: 10px 0 2px;
  font-weight: 600;

  &:hover {
    text-decoration: underline;
  }
}
</style>
