<script setup lang="ts">
import { computed } from 'vue';
import ReceiptRecordMaterialTables from '@/components/inventory/ReceiptRecordMaterialTables.vue';
import type { PurchaseOrderReadDetail, PurchaseReadLine } from '@/types/purchaseOrderReadDetail';
import { warehouseQuantities, warehouseTotals } from '../warehouse-quantity';

/** 仓库看的材料明细：按材料类别分表，只有数量，没有价格 */
const props = defineProps<{ order: PurchaseOrderReadDetail; taskReceipts: boolean }>();

const receipt = computed(() => ({
  source: 'ORDER' as const,
  data: { lines: props.order.lines },
  showDemand: props.taskReceipts,
  formatQuantities: (line: PurchaseReadLine) => warehouseQuantities(line, props.taskReceipts),
  totals: warehouseTotals(props.order, props.taskReceipts)
}));
</script>

<template>
  <ReceiptRecordMaterialTables class="inbound-records" :receipt="receipt" />
</template>

<style lang="scss">
@use '@/views/inventory/inbound-records';
</style>
