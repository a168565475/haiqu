<script setup lang="ts">
import ProductDetailsTable from '@/components/common/ProductDetailsTable.vue'
import ProductListSummary from '@/components/common/ProductListSummary.vue'

defineProps<{
  products: { name: string; specification: string; color: string; material: string; quantity: string; voucher?: string }[]
  quantityLabel?: string
}>()
</script>

<template>
  <ElTooltip :trigger="['hover', 'focus']" :show-after="250" placement="bottom" popper-class="product-details-popper">
    <template #content>
      <ProductDetailsTable :products="products" show-quantity :quantity-label="quantityLabel || '本次入库'"
        :show-voucher="products.some(item => item.voucher)" />
    </template>
    <ProductListSummary :label="products[0]?.color || '—'" :count="products.length" tabindex="0" />
  </ElTooltip>
</template>
