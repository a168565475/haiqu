<script setup lang="ts">
import { computed } from 'vue';
import { useOrderFormContext } from '../form-context';
import { disablePastDeliveryDate } from '../use-bulk-terms';

/** 表格上方：批次类型，以及按分类批量填供应商和交期 */
const {
  isBatchMode,
  isSampleSource,
  batchType,
  saving,
  lines,
  canWriteLines,
  sourceLoading,
  optionsLoading,
  bulkSupplierCategory,
  supplierCategories,
  bulkSupplierId,
  bulkSupplierLines,
  bulkSupplierOptions,
  bulkSupplierEmptyText,
  bulkDeliveryDate,
  supplierName,
  refreshBulkSupplier,
  applyBulkSupplier,
  applyBulkDeliveryDate,
  canCreateSupplier,
  supplierCreateVisible,
  sectionCounts,
  selectedSections,
  sectionPickerOpen,
  detailFullscreen
} = useOrderFormContext();

const bulkSupplierPlaceholder = computed(() => {
  if (!bulkSupplierCategory.value) return '请先选择分类';
  return bulkSupplierCategory.value === '__all__' ? '选择后同步全部' : '选择后同步本分类';
});
const canPickSections = computed(
  () => sectionCounts.value.size > 1 || Boolean(selectedSections.value && sectionCounts.value.size)
);
</script>

<template>
  <header class="line-toolbar">
    <h2 class="text-15px font-600 leading-24px">{{ isSampleSource ? '样品采购需求' : '采购明细' }}</h2>
    <span class="text-secondary">{{ lines.length }} 项</span>
    <label v-if="isBatchMode" class="toolbar-field ml-8px" data-testid="purchase-batch-type">
      <span>批次类型</span>
      <ElSelect v-model="batchType" class="w-100px" aria-label="批次类型" :disabled="saving">
        <ElOption value="NORMAL" label="正常采购" />
        <ElOption value="SUPPLEMENT" label="补料" />
      </ElSelect>
    </label>

    <div class="toolbar-field ml-auto" role="group" aria-label="批量填写">
      <span>批量填写</span>
      <ElSelect
        v-model="bulkSupplierCategory"
        class="w-124px"
        data-testid="purchase-bulk-supplier-category"
        filterable
        clearable
        :value-on-clear="null"
        aria-label="统一供应商分类"
        :disabled="!canWriteLines || sourceLoading || !lines.length"
        placeholder="选择分类"
        @change="refreshBulkSupplier"
      >
        <ElOption label="全部分类" value="__all__" />
        <ElOption v-for="category in supplierCategories" :key="category" :label="category" :value="category" />
      </ElSelect>
      <ElSelect
        v-model="bulkSupplierId"
        class="w-180px"
        data-testid="purchase-bulk-supplier"
        filterable
        clearable
        aria-label="统一供应商"
        :disabled="!canWriteLines || sourceLoading || !bulkSupplierLines.length"
        :placeholder="bulkSupplierPlaceholder"
        :no-data-text="bulkSupplierEmptyText"
        @change="applyBulkSupplier"
      >
        <template #label="{ value, label }">{{ supplierName(value) || label }}</template>
        <ElOption
          v-for="supplier in bulkSupplierOptions"
          :key="supplier.id"
          :label="supplier.supplier_name"
          :value="supplier.id"
        />
      </ElSelect>
      <div class="w-140px" data-testid="purchase-bulk-delivery-date">
        <ElDatePicker
          v-model="bulkDeliveryDate"
          class="bulk-date"
          type="date"
          value-format="YYYY-MM-DD"
          format="YYYY-MM-DD"
          aria-label="统一交期"
          :disabled-date="disablePastDeliveryDate"
          :disabled="!canWriteLines || !lines.length"
          placeholder="全部交期"
          @change="applyBulkDeliveryDate"
        />
      </div>
    </div>
    <ElButton
      v-if="canCreateSupplier"
      link
      type="primary"
      :disabled="!canWriteLines || optionsLoading || sourceLoading"
      data-testid="purchase-create-supplier"
      @click="supplierCreateVisible = true"
    >
      新建供应商
    </ElButton>
    <ElButton
      v-if="canPickSections"
      data-testid="purchase-pick-sections"
      :disabled="!canWriteLines || sourceLoading"
      @click="sectionPickerOpen = true"
    >
      选择分区
    </ElButton>
    <ElButton data-testid="purchase-detail-fullscreen" @click="detailFullscreen = !detailFullscreen">
      {{ detailFullscreen ? '退出全屏' : '全屏' }}
    </ElButton>
  </header>
</template>

<style scoped lang="scss">
.line-toolbar {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 8px 12px 8px 16px;
}

.toolbar-field {
  display: flex;
  align-items: center;
  gap: 8px;

  > span {
    color: var(--erp-color-text-secondary);
    white-space: nowrap;
  }
}

.toolbar-field :deep(.bulk-date) {
  width: 100%;
}
</style>
