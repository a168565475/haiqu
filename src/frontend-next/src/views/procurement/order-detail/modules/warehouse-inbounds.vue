<script setup lang="ts">
import { computed } from 'vue';
import ReceiptRecordMaterialTables from '@/components/inventory/ReceiptRecordMaterialTables.vue';
import PurchaseInboundHistory from '@/components/procurement/PurchaseInboundHistory.vue';
import type { PurchaseOrderReadDetail } from '@/types/purchaseOrderReadDetail';

/** 仓库看的入库记录：一次入库一条，展开看这一批的材料、颜色和库位 */
const props = defineProps<{ order: PurchaseOrderReadDetail; taskReceipts: boolean }>();

/** 入库明细没存颜色，按采购行补上 */
const inboundColors = computed(
  () => props.order.inbound_colors ?? Object.fromEntries(props.order.lines.map(line => [line.id, line.color]))
);
</script>

<template>
  <PurchaseInboundHistory
    class="inbound-records"
    :purchase-order-id="taskReceipts ? undefined : order.id"
    :inbounds="order.inbounds"
    :hide-material-section="order.source_type === 'SAMPLE'"
    embedded
  >
    <template #material-details="{ record, quantity }">
      <ReceiptRecordMaterialTables
        :receipt="{
          source: 'PURCHASE',
          data: record,
          productionTaskNumber: order.production_task_number,
          fallbackColors: inboundColors,
          formatQuantity: quantity
        }"
      />
    </template>
  </PurchaseInboundHistory>
</template>

<style lang="scss">
@use '@/views/inventory/inbound-records';
</style>
