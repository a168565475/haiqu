<script setup lang="ts">
import { useOrderFormContext } from '../../form-context';
import type { PurchaseLineDraft } from '../../types';
import { disablePastDeliveryDate } from '../../use-bulk-terms';

const props = defineProps<{ line: PurchaseLineDraft; index: number }>();
const {
  gridColumns,
  canWriteLines,
  editLine,
  onLineDeliveryChange,
  copyGridTerm,
  pasteGridTerm,
  handleGridNavigation
} = useOrderFormContext();

const change = (value: string | null) => editLine(props.line, { delivery_date: value ?? '' });
</script>

<template>
  <div
    data-grid-field
    :data-grid-row="index"
    :data-grid-column="gridColumns.delivery"
    data-testid="purchase-line-delivery-date"
    @copy.capture="copyGridTerm($event, line, 'delivery_date')"
    @paste.capture="pasteGridTerm($event, line, 'delivery_date')"
    @keydown.capture="handleGridNavigation($event, index, gridColumns.delivery)"
  >
    <ElDatePicker
      class="delivery-date"
      :model-value="line.delivery_date"
      type="date"
      :automatic-dropdown="false"
      value-format="YYYY-MM-DD"
      format="YYYY-MM-DD"
      :aria-label="`第 ${index + 1} 行采购交期`"
      :disabled-date="disablePastDeliveryDate"
      :disabled="!canWriteLines"
      placeholder="选择交期"
      @update:model-value="change"
      @change="onLineDeliveryChange(line)"
    />
  </div>
</template>

<style scoped lang="scss">
div :deep(.delivery-date) {
  width: 100%;
}
</style>
