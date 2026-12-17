<script setup lang="ts">
import { computed } from 'vue'
import ProductDetailsTable from '@/components/common/ProductDetailsTable.vue'
import ProductListSummary from '@/components/common/ProductListSummary.vue'
import type { WageSchemeLine } from '@/types/workshopReporting'

const props = defineProps<{ line: WageSchemeLine }>()
const products = computed(() => (props.line.source_products ?? []).map(source => ({
  ...source, quantity: source.quantity == null ? '—' : [source.quantity.toLocaleString('zh-CN'), source.unit].filter(Boolean).join(' '),
})))
const colors = computed(() => [...new Set(products.value.length ? products.value.map(p => p.color || '—') : props.line.source_colors)])
</script>

<template>
  <ElTooltip :disabled="!products.length" :trigger="['hover', 'focus']" :show-after="250" placement="right"
    :fallback-placements="['left', 'bottom', 'top']" popper-class="product-details-popper">
    <template #content><ProductDetailsTable :products="products" color-material-only show-quantity /></template>
    <ProductListSummary :label="colors[0] || '—'" :count="colors.length" tabindex="0" />
  </ElTooltip>
</template>
