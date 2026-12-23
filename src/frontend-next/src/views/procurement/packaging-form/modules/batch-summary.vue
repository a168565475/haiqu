<script setup lang="ts">
/** 底部操作栏左侧：本批填了多少、共多少钱 */
defineProps<{
  quantityError: string;
  pricedCount: number;
  completeCount: number;
  supplierCount: number;
  draftCount: number;
  total: string;
}>();
</script>

<template>
  <div class="mr-auto flex flex-wrap items-center gap-x-16px text-secondary" aria-live="polite">
    <span v-if="quantityError" class="text-danger" role="alert">{{ quantityError }}</span>
    <span>采购明细 {{ pricedCount }} 项，已完整填写 {{ completeCount }} 项</span>
    <span>已选供应商 {{ supplierCount }} 家</span>
    <span v-if="draftCount">已保存 {{ draftCount }} 张供应商草稿</span>
  </div>
  <span class="text-secondary">采购总金额</span>
  <strong class="mr-12px text-18px font-600" data-testid="packaging-total">{{ total }}</strong>
</template>
