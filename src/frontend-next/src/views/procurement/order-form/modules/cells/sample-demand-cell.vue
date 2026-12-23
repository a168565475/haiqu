<script setup lang="ts">
import { computed } from 'vue';
import { useOrderFormContext } from '../../form-context';
import { formatSuggestedQuantity, isWeightLine } from '../../line-quantity';
import type { PurchaseLineDraft } from '../../types';

/** 打样需求量和仓库可供量；按公斤采购的材料单位对不上，到打样需求里看 */
const props = defineProps<{ line: PurchaseLineDraft }>();
const { isPipePurchaseLine } = useOrderFormContext();
const unit = computed(
  () => props.line.sample_demand_unit || (isPipePurchaseLine(props.line) ? '米' : props.line.source_unit_text)
);
</script>

<template>
  <span v-if="isWeightLine(line)" class="text-secondary">见打样需求</span>
  <div v-else class="leading-18px">
    <span class="block truncate">需求 {{ formatSuggestedQuantity(line.sample_demand_quantity) }} {{ unit }}</span>
    <span class="block truncate text-secondary">
      可供 {{ formatSuggestedQuantity(line.sample_supply_quantity) }} {{ unit }}
    </span>
  </div>
</template>
