<script setup lang="ts">
import type { FinishedOverviewOrder } from '@/types/finishedOverview';
import { formatPlaceLocation } from '../board';
import PieceCount from './piece-count.vue';

defineProps<{ order: FinishedOverviewOrder; canEditLegacy: boolean }>();
const emit = defineEmits<{ editLegacy: [order: FinishedOverviewOrder] }>();
</script>

<template>
  <div class="order-detail">
    <h2>{{ order.products || order.number }}</h2>
    <div class="detail-identity">
      <span v-if="order.products">{{ order.number }}</span>
      <span>{{ order.ship_date ? `出货日 ${order.ship_date}` : '没定出货日' }}</span>
      <button v-if="order.legacy_id && canEditLegacy" type="button" @click="emit('editLegacy', order)">改日期</button>
    </div>
    <dl class="detail-totals">
      <div>
        <dt>订了</dt>
        <dd><PieceCount :value="order.ordered" /></dd>
      </div>
      <div>
        <dt>已出</dt>
        <dd><PieceCount :value="order.shipped" /></dd>
      </div>
      <div>
        <dt>在库</dt>
        <dd><PieceCount :value="order.stock" /></dd>
      </div>
      <div>
        <dt>还差</dt>
        <dd><PieceCount :value="order.short" /></dd>
      </div>
    </dl>

    <table v-if="order.places.length" :aria-label="`${order.number} 在库明细`">
      <thead>
        <tr>
          <th>库位</th>
          <th>颜色</th>
          <th>数量</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(place, index) in order.places" :key="index">
          <td>{{ formatPlaceLocation(place) }}</td>
          <td>{{ place.color || '—' }}</td>
          <td><PieceCount :value="place.quantity" /></td>
        </tr>
      </tbody>
    </table>
    <p v-else>当前没有在库批次</p>
    <p v-if="order.note">备注：{{ order.note }}</p>
  </div>
</template>

<style scoped lang="scss">
.order-detail {
  color: var(--erp-color-text-primary);
  font-size: 14px;
  line-height: 1.45;
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;

  h2 {
    font-size: 17px;
    font-weight: 600;
  }

  p {
    margin-top: 12px;
    white-space: pre-wrap;
  }
}

.detail-identity {
  display: flex;
  min-height: 32px;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 16px;
  color: var(--erp-color-text-muted);

  button {
    height: 32px;
    margin-left: auto;
    color: var(--erp-color-info);
    font-weight: 600;

    &:hover {
      text-decoration: underline;
    }
  }
}

.detail-totals {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(106px, 1fr));
  gap: 8px;
  margin: 12px 0 16px;

  dt {
    color: var(--erp-color-text-muted);
    font-size: 13px;
  }

  dd {
    font-size: 18px;
    font-weight: 700;
  }
}

table {
  width: 100%;
  table-layout: fixed;
  border-collapse: collapse;
}

th,
td {
  height: 34px;
  padding: 4px 8px;
  text-align: left;

  &:last-child {
    width: max(24%, 104px);
    text-align: right;
  }
}

th {
  background: var(--erp-color-subtle);
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  font-weight: 500;
}

th,
tbody tr:not(:last-child) td {
  border-bottom: 1px solid var(--erp-color-border);
}
</style>
