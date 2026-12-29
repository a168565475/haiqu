<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { injectWageForm } from '../use-wage-form';
import PartVariants from './part-variants.vue';

/** 金工按管材勾选工序，一次生成多行明细；已在明细里的不能再选 */
const {
  metalOperationPickerVisible,
  bomItemsForCraft,
  metalOperationOptions,
  metalOperationKey,
  selectedMetalOperationKeys,
  existingMetalOperationKeys,
  toggleMetalOperation,
  addMetalOperationLines
} = injectWageForm();

const added = (pipeId: string, operationId: string) =>
  existingMetalOperationKeys.value.has(metalOperationKey(pipeId, operationId));
</script>

<template>
  <AppWindowDialog
    v-model="metalOperationPickerVisible"
    class="metal-operation-dialog"
    title="选择金工工序"
    :width="960"
    :minimizable="false"
    destroy-on-close
  >
    <div v-if="bomItemsForCraft.length && metalOperationOptions.length" class="flex-col gap-16px">
      <section v-for="pipe in bomItemsForCraft" :key="pipe.id" data-testid="metal-pipe" :data-part="pipe.name">
        <h3 v-if="!pipe.variants" class="mb-8px break-words font-600">{{ pipe.display_label || pipe.label }}</h3>
        <PartVariants v-else class="mb-8px max-w-420px" :label="pipe.label" :variants="pipe.variants" />
        <div class="flex flex-wrap gap-8px">
          <button
            v-for="operation in metalOperationOptions"
            :key="operation.id"
            type="button"
            class="operation-tag"
            :aria-pressed="selectedMetalOperationKeys.has(metalOperationKey(pipe.id, operation.id))"
            :disabled="added(pipe.id, operation.id)"
            :title="added(pipe.id, operation.id) ? '已在工价明细中' : undefined"
            @click="toggleMetalOperation(metalOperationKey(pipe.id, operation.id))"
          >
            {{ operation.name }}
          </button>
        </div>
      </section>
    </div>
    <p v-else class="text-secondary">
      {{
        bomItemsForCraft.length
          ? '还没有管材工序，关掉这个窗口，点“编辑工序”先建几道。'
          : '请先选择有管材 BOM 的排产产品。'
      }}
    </p>
    <template #footer>
      <div class="flex justify-end gap-8px">
        <ElButton @click="metalOperationPickerVisible = false">取消</ElButton>
        <ElButton
          type="primary"
          data-testid="generate-wage-lines"
          :disabled="!selectedMetalOperationKeys.size"
          @click="addMetalOperationLines"
        >
          生成明细
        </ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.operation-tag {
  max-width: 100%;
  min-height: 32px;
  padding: 5px 12px;
  border: 1px solid var(--erp-color-control-border);
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-text-primary);
  background: var(--erp-color-surface);
  font: inherit;
  text-align: left;
  overflow-wrap: anywhere;
  cursor: pointer;

  &:not(:disabled):hover {
    border-color: var(--erp-color-brand);
  }

  &[aria-pressed='true'] {
    border-color: var(--erp-color-brand);
    color: var(--erp-color-selected-text);
    background: var(--erp-color-selected);
  }

  &:disabled {
    color: var(--erp-color-text-disabled);
    background: var(--erp-color-disabled);
    cursor: not-allowed;
  }
}
</style>
