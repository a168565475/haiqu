<script setup lang="ts">
import { computed } from 'vue';
import { number } from '../../bomEditorHelpers';
import { injectBomEditor } from '../use-bom-editor';

/** 各来源数量排成一行；对不上时在同一行填写确认原因 */
const editor = injectBomEditor();
const { bom, quantityMismatch, quantityReason, canVerify, canSync, syncingQuantity } = editor;

const quantities = computed(() => {
  const current = bom.value;
  if (!current) return [];
  return [
    { label: '订单依据数量', value: current.order_quantity },
    { label: '当前任务数量', value: current.current_order_quantity },
    { label: 'Excel 原表数量', value: current.source_quantity },
    { label: '生产批次数量', value: current.batch_quantity },
    { label: '数量差异', value: current.quantity_difference }
  ];
});
const outdated = computed(() => bom.value?.is_order_quantity_outdated || bom.value?.is_order_product_outdated);
</script>

<template>
  <section class="quantity-bar" aria-label="数量对比与确认">
    <dl class="flex flex-wrap gap-x-24px gap-y-4px">
      <div v-for="item in quantities" :key="item.label" class="flex gap-8px">
        <dt class="text-secondary">{{ item.label }}</dt>
        <dd class="font-500 tabular-nums">{{ number(item.value) }}</dd>
      </div>
    </dl>
    <ElInput
      v-if="quantityMismatch"
      v-model="quantityReason"
      class="min-w-280px flex-1"
      aria-label="数量差异确认原因"
      maxlength="500"
      show-word-limit
      placeholder="填写数量差异确认原因"
      :disabled="!canVerify"
    />
    <span v-else-if="bom?.batch_quantity_unallocated" class="text-warning">
      批次未明确分到本款颜色，当前无法核对批次数量
    </span>
    <span v-else class="text-success">数量一致，无需填写差异原因</span>
    <ElButton
      v-if="outdated && canSync"
      class="ml-auto"
      type="warning"
      plain
      :loading="syncingQuantity"
      @click="editor.requestOrderQuantitySync(false)"
    >
      同步订单信息
    </ElButton>
  </section>
</template>

<style scoped lang="scss">
.quantity-bar {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 24px;
  min-height: 48px;
  padding: 8px 16px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}
</style>
