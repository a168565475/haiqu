<script setup lang="ts">
import { computed } from 'vue';
import { ArrowDown } from '@element-plus/icons-vue';
import { useOrderFormContext } from '../form-context';

/** 底部操作栏左侧：供应商、合计金额和另外两种保存方式 */
const {
  isPreviewMode,
  selectedLines,
  selectedSupplierCount,
  supplierBatchOptions,
  totalAmount,
  canSubmitSupplierBatch,
  canWriteLines,
  sourceLoading,
  saving,
  pendingSupplierBatch,
  sectionPickerOpen,
  awaitingSection,
  openSupplierBatchReview,
  saveDraft
} = useOrderFormContext();

const supplierText = computed(() => supplierBatchOptions.value.map(item => `${item.name} ${item.count} 项`).join('、'));
</script>

<template>
  <div class="mr-auto min-w-0 flex items-center gap-20px" data-testid="purchase-summary">
    <span class="whitespace-nowrap">
      {{ isPreviewMode ? '采购需求预览' : '采购明细' }}
      <strong class="font-600">{{ selectedLines.length }}</strong>
      项
    </span>
    <span class="min-w-0 truncate" :title="supplierText">
      已选供应商
      <strong class="font-600">{{ selectedSupplierCount }}</strong>
      家
      <span v-if="supplierText" class="ml-4px text-secondary">{{ supplierText }}</span>
    </span>
  </div>
  <span class="mr-8px whitespace-nowrap" data-testid="purchase-total">
    采购总金额
    <strong class="ml-4px text-18px font-600">
      {{ totalAmount === '待计算' ? totalAmount : `¥ ${totalAmount}` }}
    </strong>
  </span>
  <ElDropdown v-if="canSubmitSupplierBatch" trigger="click" placement="top-end" @command="openSupplierBatchReview">
    <ElButton
      plain
      type="primary"
      data-testid="purchase-submit-supplier"
      :loading="saving && Boolean(pendingSupplierBatch)"
      :disabled="!canWriteLines || sourceLoading || !supplierBatchOptions.length"
    >
      按供应商保存
      <ElIcon class="ml-4px"><ArrowDown /></ElIcon>
    </ElButton>
    <template #dropdown>
      <ElDropdownMenu>
        <ElDropdownItem v-for="supplier in supplierBatchOptions" :key="supplier.id" :command="supplier.id">
          {{ supplier.name }} · {{ supplier.count }} 项
        </ElDropdownItem>
      </ElDropdownMenu>
    </template>
  </ElDropdown>
  <ElButton
    data-testid="purchase-save-draft"
    :loading="saving && !pendingSupplierBatch"
    :disabled="sectionPickerOpen || awaitingSection || saving || Boolean(pendingSupplierBatch)"
    @click="saveDraft"
  >
    保存草稿
  </ElButton>
</template>
