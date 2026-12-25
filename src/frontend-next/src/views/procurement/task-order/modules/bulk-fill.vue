<script setup lang="ts">
import { computed } from 'vue';
import { disablePastDeliveryDate } from '../../order-form/use-bulk-terms';
import { useTaskOrderContext } from '../task-order-context';

/** 批量填写：先选分类再选供应商，交期一次填给全部物料 */
const {
  canWriteLines,
  canCreateSupplier,
  taskLines,
  bulkSupplierCategory,
  bulkSupplierId,
  bulkSupplierLines,
  bulkSupplierOptions,
  bulkSupplierEmptyText,
  bulkDeliveryDate,
  supplierCategories,
  supplierName,
  refreshBulkSupplier,
  applyBulkSupplier,
  applyBulkDeliveryDate
} = useTaskOrderContext();
const emit = defineEmits<{ create: [] }>();
const disabled = computed(() => !canWriteLines.value || !taskLines.value.length);
</script>

<template>
  <div class="flex flex-wrap items-center gap-8px" role="group" aria-label="批量填写">
    <span class="text-secondary">批量填写</span>
    <ElSelect
      v-model="bulkSupplierCategory"
      class="w-112px!"
      clearable
      :value-on-clear="null"
      aria-label="物料分类"
      placeholder="选择分类"
      :disabled="disabled"
      @change="refreshBulkSupplier"
    >
      <ElOption label="全部分类" value="__all__" />
      <ElOption v-for="category in supplierCategories" :key="category" :label="category" :value="category" />
    </ElSelect>
    <ElSelect
      v-model="bulkSupplierId"
      class="w-168px!"
      filterable
      clearable
      aria-label="统一供应商"
      :placeholder="bulkSupplierCategory ? '选择供应商' : '先选分类'"
      :disabled="disabled || !bulkSupplierLines.length"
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
    <ElDatePicker
      v-model="bulkDeliveryDate"
      class="bulk-date"
      type="date"
      value-format="YYYY-MM-DD"
      aria-label="统一交期"
      placeholder="全部交期"
      :disabled-date="disablePastDeliveryDate"
      :disabled="disabled"
      @change="applyBulkDeliveryDate"
    />
    <ElButton v-if="canCreateSupplier" link type="primary" :disabled="disabled" @click="emit('create')">
      新建供应商
    </ElButton>
  </div>
</template>

<style scoped>
[role='group'] :deep(.bulk-date.el-date-editor) {
  width: 136px;
}
</style>
