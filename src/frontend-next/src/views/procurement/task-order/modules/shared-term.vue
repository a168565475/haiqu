<script setup lang="ts">
import { computed } from 'vue';
import { needsBrace } from '@/utils/mergedCells';
import RightBrace from '@/components/common/RightBrace.vue';
import DeliveryCell from '../../order-form/modules/cells/delivery-cell.vue';
import SupplierCell from '../../order-form/modules/cells/supplier-cell.vue';
import type { TaskLineDraft } from '../task-lines';
import { useTaskOrderContext } from '../task-order-context';

/** 供应商或交期。默认一行一格；整个分类填成一样了才合成一格，用右括号括住，改一次都改 */
const props = defineProps<{ line: TaskLineDraft; index: number; field: 'supplier_id' | 'delivery_date' }>();
const { canWriteLines, taskLines, termSizes, setSizes, canSeparate, separateTerm } = useTaskOrderContext();

const isSupplier = computed(() => props.field === 'supplier_id');
const size = computed(() => termSizes[props.field].value[props.index]);
/** 供应商左边是每行一个的采购量；交期左边是单价，一套的单价已经括过就不重复画 */
const brace = computed(() => {
  const left = isSupplier.value ? taskLines.value.map(() => 1) : setSizes.value;
  return needsBrace(termSizes[props.field].value, left, props.index);
});
</script>

<template>
  <RightBrace v-if="brace" />
  <div :class="{ 'pl-8px': brace }">
    <SupplierCell v-if="isSupplier" :line="line" :index="index" />
    <DeliveryCell v-else :line="line" :index="index" />
    <button
      v-if="size > 1 && canWriteLines && canSeparate(field, index)"
      type="button"
      class="separate"
      :aria-label="`这 ${size} 行分开选${isSupplier ? '供应商' : '交期'}`"
      @click="separateTerm(field, index)"
    >
      分开选
    </button>
  </div>
</template>

<style scoped lang="scss">
.separate {
  display: block;
  width: 100%;
  margin-top: 2px;
  padding: 0;
  border: 0;
  color: var(--erp-color-text-secondary);
  background: transparent;
  font-size: 12px;
  line-height: 18px;
  text-align: center;
  cursor: pointer;

  &:hover,
  &:focus-visible {
    color: var(--el-color-primary);
  }
}
</style>
