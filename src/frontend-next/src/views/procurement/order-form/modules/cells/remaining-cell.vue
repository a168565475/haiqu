<script setup lang="ts">
import { computed } from 'vue';
import { compactDecimal } from '@/utils/compactDecimal';
import { useOrderFormContext } from '../../form-context';
import { formatSuggestedQuantity, isWeightLine } from '../../line-quantity';
import type { PurchaseLineDraft } from '../../types';

/** 打样单还要采购的量 */
const props = defineProps<{ line: PurchaseLineDraft }>();
const { isPipePurchaseLine, weightSuggestedQuantity } = useOrderFormContext();

const quantity = computed(() => {
  const { line } = props;
  if (isWeightLine(line)) {
    const weight = weightSuggestedQuantity(line);
    return { primary: weight ? `${formatSuggestedQuantity(weight)} kg` : '待填写重量', detail: '' };
  }
  const suggested = formatSuggestedQuantity(line.required_quantity || line.source_quantity_text);
  if (isPipePurchaseLine(line)) return { primary: `${suggested} 米`, detail: '' };
  if (line.raw_bar_length_m) return { primary: `${compactDecimal(line.suggested_purchase_meters)} 米`, detail: '' };
  return { primary: suggested, detail: line.source_unit_text || '单位未识别' };
});
</script>

<template>
  <span data-testid="purchase-line-remaining">
    <strong class="font-500">{{ quantity.primary }}</strong>
    <small v-if="quantity.detail" class="ml-4px text-12px text-secondary">{{ quantity.detail }}</small>
  </span>
</template>
