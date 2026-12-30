<script setup lang="ts">
import { formatQuantity } from '@/utils/format';
import type { FinishedOverviewOrder } from '@/types/finishedOverview';
import { formatPlaceLocation } from '../use-finished-overview';

defineProps<{ order: FinishedOverviewOrder }>();
</script>

<template>
  <div class="detail-row">
    <table v-if="order.places.length" :aria-label="`${order.number} 在库明细`">
      <colgroup>
        <col class="location" />
        <col />
        <col class="color" />
        <col class="quantity" />
      </colgroup>
      <thead>
        <tr>
          <th>库位</th>
          <th>品名</th>
          <th>颜色</th>
          <th>数量</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(place, idx) in order.places" :key="idx">
          <td>{{ formatPlaceLocation(place) }}</td>
          <td>{{ place.product || '—' }}</td>
          <td>{{ place.color || '—' }}</td>
          <td>{{ formatQuantity(place.quantity) }}</td>
        </tr>
      </tbody>
    </table>
    <p v-else>当前没有在库批次</p>
    <p v-if="order.note">备注：{{ order.note }}</p>
  </div>
</template>

<style scoped lang="scss">
.detail-row {
  padding: 4px 20px 8px;
  background: var(--erp-color-subtle);
  overflow-wrap: anywhere;

  p {
    padding-top: 6px;
    color: var(--erp-color-text-secondary);
    white-space: pre-wrap;
  }
}

table {
  width: 100%;
  table-layout: fixed;
  border-collapse: collapse;
  text-align: left;

  .location {
    width: 26%;
  }

  .color {
    width: 24%;
  }

  .quantity {
    width: 16%;
  }
}

th,
td {
  height: 34px;
  padding: 4px 8px;
  border-bottom: 1px solid var(--erp-color-border);
  text-align: left;

  &:last-child {
    text-align: right;
  }
}

th {
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  font-weight: 500;
}

tbody tr:last-child td {
  border-bottom: 0;
}
</style>
