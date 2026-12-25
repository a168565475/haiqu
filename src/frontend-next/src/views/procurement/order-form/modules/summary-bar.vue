<script setup lang="ts">
import { useOrderFormContext } from '../form-context';

/** 底部操作栏左侧：供应商、合计金额和保存草稿 */
const { lines, selectedSupplierCount, totalAmount, saving, saveDraft } = useOrderFormContext();
</script>

<template>
  <div class="mr-auto min-w-0 flex items-center gap-20px" data-testid="purchase-summary">
    <span class="whitespace-nowrap">
      要买的料
      <strong class="font-600">{{ lines.length }}</strong>
      项
    </span>
    <span class="whitespace-nowrap">
      已选供应商
      <strong class="font-600">{{ selectedSupplierCount }}</strong>
      家
    </span>
  </div>
  <span class="mr-8px whitespace-nowrap" data-testid="purchase-total">
    采购总金额
    <strong class="ml-4px text-18px font-600">
      {{ totalAmount === '待计算' ? totalAmount : `¥ ${totalAmount}` }}
    </strong>
  </span>
  <ElButton data-testid="purchase-save-draft" :disabled="saving" @click="saveDraft">保存草稿</ElButton>
</template>
