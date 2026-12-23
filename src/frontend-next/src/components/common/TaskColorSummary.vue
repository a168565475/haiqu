<script setup lang="ts">
import { computed } from 'vue'
import type { TaskProductDetail } from '@/types/taskProducts'
import { compactDecimal } from '@/utils/compactDecimal'
import ProductDetailsTable from './ProductDetailsTable.vue'
import ProductListSummary from './ProductListSummary.vue'

const props = defineProps<{
  products?: TaskProductDetail[]
  fallback?: string
  showMaterial?: boolean
  quantityLabel?: string
}>()
const details = computed(() => (props.products ?? []).map(item => ({
  ...item,
  quantity: item.quantity === '' ? '—' : [compactDecimal(item.quantity), item.unit].filter(Boolean).join(' '),
})))
const label = computed(() => {
  const first = details.value[0]
  return [first?.color || props.fallback, props.showMaterial && first?.material].filter(Boolean).join(' / ') || '—'
})
const differentProducts = computed(() => new Set(details.value.map(p => JSON.stringify([p.name, p.specification]))).size > 1)
</script>

<template>
  <ElTooltip v-if="details.length" :trigger="['hover', 'focus']" :show-after="250" placement="right"
    :fallback-placements="['left', 'bottom', 'top']" popper-class="product-details-popper">
    <template #content>
      <ProductDetailsTable :products="details" :color-material-only="!differentProducts" show-quantity
        :quantity-label="quantityLabel || '数量'" :show-voucher="details.some(item => item.voucher)" />
    </template>
    <ProductListSummary :label="label" :count="details.length" tabindex="0" />
  </ElTooltip>
  <span v-else>{{ label }}</span>
</template>
