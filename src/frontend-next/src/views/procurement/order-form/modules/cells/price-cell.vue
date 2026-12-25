<script setup lang="ts">
import PurchaseSetPriceCell from '../../../PurchaseSetPriceCell.vue';
import { useOrderFormContext } from '../../form-context';
import type { PurchaseLineDraft } from '../../types';

defineProps<{ line: PurchaseLineDraft; index: number }>();
const { gridColumns, isBatchMode, canWriteLines, purchasePriceUnit, editingSetId, editLine, handleGridNavigation } =
  useOrderFormContext();
</script>

<template>
  <div
    data-grid-field
    :data-grid-row="index"
    :data-grid-column="gridColumns.price"
    data-testid="purchase-line-unit-price"
    @keydown.capture="handleGridNavigation($event, index, gridColumns.price)"
  >
    <PurchaseSetPriceCell
      :line="line"
      :unit="purchasePriceUnit(line)"
      :label="`第 ${index + 1} 行采购单价`"
      :allow-set="isBatchMode && Boolean(line.purchase_group_line_id)"
      :disabled="!canWriteLines"
      @input="editLine(line, { unit_price: $event })"
      @edit-set="editingSetId = line.purchase_group_line_id!"
    />
  </div>
</template>
