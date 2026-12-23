<script setup lang="ts">
import ProductDetailsTable from '@/components/common/ProductDetailsTable.vue';

interface ProductRow {
  name: string;
  specification: string;
  color: string;
  material: string;
  quantity?: string;
}

/** 列表只显示第一款产品，悬停或聚焦时列出全部 */
defineProps<{ products: ProductRow[]; showQuantity?: boolean }>();
</script>

<template>
  <ElTooltip
    placement="right"
    :fallback-placements="['left', 'bottom', 'top']"
    :trigger="['hover', 'focus']"
    :show-after="250"
    popper-class="product-details-popper"
  >
    <template #content><ProductDetailsTable :products="products" :show-quantity="showQuantity" /></template>
    <div class="flex gap-6px" tabindex="0" data-product-cell>
      <span class="min-w-0 ellipsis-text">{{ products[0]?.name || '—' }}</span>
      <span v-if="products.length > 1" class="shrink-0 text-primary font-600">+{{ products.length - 1 }}</span>
    </div>
  </ElTooltip>
</template>
