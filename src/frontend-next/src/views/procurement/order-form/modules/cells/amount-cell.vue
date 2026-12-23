<script setup lang="ts">
import { useOrderFormContext } from '../../form-context';
import type { PurchaseLineDraft } from '../../types';

defineProps<{ line: PurchaseLineDraft }>();
const { lineAmount } = useOrderFormContext();
</script>

<template>
  <span class="font-500" data-testid="purchase-line-amount">{{ lineAmount(line) }}</span>
</template>
