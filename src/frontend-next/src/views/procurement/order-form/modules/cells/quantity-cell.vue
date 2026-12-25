<script setup lang="ts">
import { computed } from 'vue';
import { useOrderFormContext } from '../../form-context';
import { purchaseLineKey } from '../../group-lines';
import { isWeightLine, isWeightPipeLine, setPipePurchaseMeters } from '../../line-quantity';
import type { PurchaseLineDraft } from '../../types';
import { focusPipeQuantity } from '../../use-grid-navigation';

/** 样品米制管材在弹出框里填米数和每根长度；重量行填公斤；其他直接填数量 */
const props = defineProps<{ line: PurchaseLineDraft; index: number }>();
const {
  gridColumns,
  canWriteLines,
  isBatchMode,
  isPipePurchaseLine,
  effectivePurchaseQuantity,
  defaultPurchaseQuantity,
  pipeQuantitySummary,
  setPipeLength,
  editLine,
  handleGridNavigation
} = useOrderFormContext();

const byWeight = computed(() => isWeightLine(props.line));
const samplePipe = computed(() => isPipePurchaseLine(props.line));
const plainUnit = computed(() => (byWeight.value ? 'kg' : props.line.source_unit_text || '单位未识别'));
const quantityPlaceholder = computed(() =>
  isBatchMode.value ? '本批采购数量' : defaultPurchaseQuantity(props.line) || '请输入'
);
</script>

<template>
  <div
    data-grid-field
    :data-grid-row="index"
    :data-grid-column="gridColumns.quantity"
    data-testid="purchase-line-quantity"
    @keydown.capture="handleGridNavigation($event, index, gridColumns.quantity)"
  >
    <ElPopover
      v-if="samplePipe && !byWeight"
      trigger="click"
      placement="top"
      :width="340"
      :show-arrow="false"
      :disabled="!canWriteLines"
      @after-enter="focusPipeQuantity(purchaseLineKey(line))"
    >
      <template #reference>
        <button
          type="button"
          class="pipe-trigger"
          data-pipe-quantity-trigger
          :aria-label="`第 ${index + 1} 行管材采购数量`"
          :disabled="!canWriteLines"
        >
          {{ pipeQuantitySummary(line) }}
        </button>
      </template>
      <div class="pipe-editor" :data-pipe-editor="purchaseLineKey(line)">
        <label>
          <span>采购数量</span>
          <ElInput
            :model-value="effectivePurchaseQuantity(line)"
            aria-label="实际采购数量（米）"
            inputmode="decimal"
            maxlength="19"
            :disabled="!canWriteLines"
            placeholder="填写米数"
            @update:model-value="setPipePurchaseMeters(line, $event)"
          >
            <template #append>米</template>
          </ElInput>
        </label>
        <label>
          <span>每根长度</span>
          <ElInput
            :model-value="line.raw_bar_length_m"
            aria-label="采购每根长度（米）"
            inputmode="decimal"
            maxlength="14"
            :disabled="!canWriteLines"
            placeholder="每根米数"
            @update:model-value="setPipeLength(line, $event)"
          >
            <template #append>米/根</template>
          </ElInput>
        </label>
      </div>
    </ElPopover>
    <ElInput
      v-else-if="line.raw_bar_length_m && !byWeight"
      :model-value="effectivePurchaseQuantity(line)"
      aria-label="实际采购数量（米）"
      inputmode="decimal"
      maxlength="19"
      :disabled="!canWriteLines"
      placeholder="填写米数"
      @update:model-value="setPipePurchaseMeters(line, $event)"
    >
      <template #append>米</template>
    </ElInput>
    <ElInput
      v-else
      :model-value="line.actual_purchase_quantity"
      :aria-label="byWeight ? '实际采购重量（kg）' : '实际采购数量'"
      inputmode="decimal"
      maxlength="24"
      :disabled="!canWriteLines"
      :placeholder="quantityPlaceholder"
      @update:model-value="editLine(line, { actual_purchase_quantity: $event })"
    >
      <template #append>{{ plainUnit }}</template>
    </ElInput>

    <ElPopover
      v-if="samplePipe && isWeightPipeLine(line)"
      trigger="click"
      placement="top"
      :width="380"
      :disabled="!canWriteLines"
    >
      <template #reference>
        <ElButton link type="primary" size="small" :disabled="!canWriteLines" aria-label="填写管材单根参数">
          单根参数
        </ElButton>
      </template>
      <div class="pipe-editor">
        <label>
          <span>每根长度</span>
          <ElInput
            :model-value="line.raw_bar_length_m"
            aria-label="采购每根长度（米）"
            inputmode="decimal"
            maxlength="17"
            :disabled="!canWriteLines"
            @update:model-value="editLine(line, { raw_bar_length_m: $event })"
          >
            <template #append>米/根</template>
          </ElInput>
        </label>
        <label>
          <span>每根标准重量</span>
          <ElInput
            :model-value="line.raw_bar_weight_kg"
            aria-label="采购每根标准重量（kg）"
            inputmode="decimal"
            maxlength="19"
            :disabled="!canWriteLines"
            @update:model-value="editLine(line, { raw_bar_weight_kg: $event })"
          >
            <template #append>kg/根</template>
          </ElInput>
        </label>
      </div>
    </ElPopover>
  </div>
</template>

<style scoped lang="scss">
.pipe-trigger {
  width: 100%;
  height: 32px;
  overflow: hidden;
  padding: 0 8px;
  border: 1px solid var(--erp-color-control-border);
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-text-regular);
  background: var(--erp-color-surface);
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;

  &:hover:not(:disabled) {
    border-color: var(--erp-color-border-strong);
  }

  &:disabled {
    color: var(--erp-color-text-disabled);
    background: var(--erp-color-disabled);
    cursor: not-allowed;
  }
}

.pipe-editor {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;

  label > span {
    display: block;
    margin-bottom: 4px;
    color: var(--erp-color-text-secondary);
  }

  :deep(.el-input-group__append) {
    padding: 0 8px;
  }
}
</style>
