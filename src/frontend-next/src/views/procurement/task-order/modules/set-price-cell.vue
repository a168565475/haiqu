<script setup lang="ts">
import { compactDecimal } from '@/utils/compactDecimal';
import { formatQuantity } from '@/utils/format';
import RightBrace from '@/components/common/RightBrace.vue';
import type { SetSpan } from '../task-lines';
import { useTaskOrderContext } from '../task-order-context';

/** 一套的单价：右括号括住这一套的料，中间写整套的价，点开可以改 */
defineProps<{ set: SetSpan }>();
const { editingSetId, canWriteLines } = useTaskOrderContext();
</script>

<template>
  <RightBrace />
  <button
    type="button"
    class="set-price"
    title="点开改这一套"
    :disabled="!canWriteLines"
    data-testid="set-price"
    @click="editingSetId = set.anchor.purchase_group_line_id!"
  >
    <strong class="font-500">{{ compactDecimal(set.anchor.set_pricing!.unit_price) }} 元/套</strong>
    <span>× {{ formatQuantity(set.anchor.set_pricing!.quantity, '套') }}</span>
  </button>
</template>

<style scoped lang="scss">
.set-price {
  display: grid;
  width: 100%;
  padding: 0 0 0 10px;
  border: 0;
  color: var(--el-color-primary);
  background: transparent;
  font: inherit;
  line-height: 20px;
  cursor: pointer;

  > span {
    color: var(--erp-color-text-secondary);
  }

  &:hover:not(:disabled) strong {
    text-decoration: underline;
  }

  &:disabled {
    color: inherit;
    cursor: default;
  }
}
</style>
