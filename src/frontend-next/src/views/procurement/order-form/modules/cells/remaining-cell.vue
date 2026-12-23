<script setup lang="ts">
import { computed } from 'vue';
import { compactDecimal } from '@/utils/compactDecimal';
import PurchaseQuantitySources from '../../../PurchaseQuantitySources.vue';
import { useOrderFormContext } from '../../form-context';
import { formatSuggestedQuantity, isWeightLine } from '../../line-quantity';
import type { PurchaseLineDraft } from '../../types';

/** 批次显示剩余采购量，可点开看各产品的建议量；其他入口显示来源建议量 */
const props = defineProps<{ line: PurchaseLineDraft }>();
const { isBatchMode, batchRemainingQuantities, isPipePurchaseLine, weightSuggestedQuantity } = useOrderFormContext();

const contributions = computed(() => props.line.batch_source?.source_snapshot.source_contributions);

function suggested(line: PurchaseLineDraft) {
  if (isWeightLine(line)) {
    const weight = weightSuggestedQuantity(line);
    return { primary: weight ? `${formatSuggestedQuantity(weight)} kg` : '待填写重量', detail: '' };
  }
  const quantity = formatSuggestedQuantity(line.required_quantity || line.source_quantity_text);
  if (isPipePurchaseLine(line)) return { primary: `${quantity} 米`, detail: '' };
  if (line.raw_bar_length_m) return { primary: `${compactDecimal(line.suggested_purchase_meters)} 米`, detail: '' };
  return { primary: quantity, detail: line.source_unit_text || '单位未识别' };
}

const quantity = computed(() =>
  isBatchMode.value
    ? (batchRemainingQuantities.value.get(props.line.purchase_group_line_id!) ?? { primary: '待核对', detail: '' })
    : suggested(props.line)
);
</script>

<template>
  <span data-testid="purchase-line-remaining">
    <PurchaseQuantitySources v-if="isBatchMode && contributions?.length" :contributions="contributions">
      {{ quantity.primary }}
    </PurchaseQuantitySources>
    <strong v-else class="font-500">{{ quantity.primary }}</strong>
    <small v-if="quantity.detail" class="ml-4px text-12px text-secondary">{{ quantity.detail }}</small>
  </span>
</template>
