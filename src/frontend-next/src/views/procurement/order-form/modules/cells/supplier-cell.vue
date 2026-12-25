<script setup lang="ts">
import { useOrderFormContext } from '../../form-context';
import type { PurchaseLineDraft } from '../../types';

const props = defineProps<{ line: PurchaseLineDraft; index: number }>();
const {
  gridColumns,
  canWriteLines,
  supplierName,
  lineSupplierOptions,
  noMatchingSupplierText,
  editLine,
  onLineSupplierChange,
  copyGridTerm,
  pasteGridTerm,
  handleGridNavigation
} = useOrderFormContext();

const change = (value?: string | null) => editLine(props.line, { supplier_id: value || null });
</script>

<template>
  <div
    data-grid-field
    :data-grid-row="index"
    :data-grid-column="gridColumns.supplier"
    data-testid="purchase-line-supplier"
    @copy.capture="copyGridTerm($event, line, 'supplier_id')"
    @paste.capture="pasteGridTerm($event, line, 'supplier_id')"
    @keydown.capture="handleGridNavigation($event, index, gridColumns.supplier)"
  >
    <ElSelect
      :model-value="line.supplier_id"
      :persistent="false"
      filterable
      clearable
      :aria-label="`第 ${index + 1} 行供应商`"
      :disabled="!canWriteLines"
      :placeholder="canWriteLines ? '选择供应商' : '当前仅预览'"
      :no-data-text="line.suggested_supplier_category ? noMatchingSupplierText : '暂无可用供应商'"
      @update:model-value="change"
      @change="onLineSupplierChange(line)"
    >
      <template #label="{ value, label }">{{ supplierName(value) || label }}</template>
      <ElOption
        v-for="supplier in lineSupplierOptions(line)"
        :key="supplier.id"
        :label="supplier.supplier_name"
        :value="supplier.id"
      />
    </ElSelect>
  </div>
</template>
