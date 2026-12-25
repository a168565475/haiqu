<script setup lang="ts">
import { useTaskOrderContext } from '../task-order-context';

/** 没有上次记录时，按分类一次选好供应商 */
const {
  canWriteLines,
  canCreateSupplier,
  taskLines,
  bulkSupplierCategory,
  bulkSupplierId,
  bulkSupplierLines,
  bulkSupplierOptions,
  bulkSupplierEmptyText,
  supplierCategories,
  supplierName,
  refreshBulkSupplier,
  applyBulkSupplier
} = useTaskOrderContext();
const emit = defineEmits<{ create: [] }>();
</script>

<template>
  <ElPopover trigger="click" placement="bottom-end" :width="300">
    <template #reference>
      <ElButton :disabled="!canWriteLines || !taskLines.length">批量选供应商</ElButton>
    </template>
    <div class="flex-col gap-8px">
      <ElSelect
        v-model="bulkSupplierCategory"
        :teleported="false"
        :value-on-clear="null"
        aria-label="物料分类"
        placeholder="先选物料分类"
        @change="refreshBulkSupplier"
      >
        <ElOption label="全部分类" value="__all__" />
        <ElOption v-for="category in supplierCategories" :key="category" :label="category" :value="category" />
      </ElSelect>
      <ElSelect
        v-model="bulkSupplierId"
        :teleported="false"
        filterable
        clearable
        aria-label="供应商"
        placeholder="再选供应商"
        :disabled="!bulkSupplierLines.length"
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
      <ElButton v-if="canCreateSupplier" class="self-start" link type="primary" @click="emit('create')">
        新建供应商
      </ElButton>
    </div>
  </ElPopover>
</template>
