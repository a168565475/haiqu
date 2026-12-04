<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  products: { id: string; label: string; filled?: boolean }[]
  label: string
  disabled?: boolean
}>()
const selected = defineModel<string>({ required: true })
const current = computed(() => props.products.find(product => product.id === selected.value))
</script>

<template>
  <ElSelect v-if="products.length > 1" v-model="selected" class="sewing-product-select" :aria-label="label" :disabled="disabled">
    <template v-if="current?.filled !== undefined" #label>
      <span class="product-choice"><span>{{ current.label }}</span><small>{{ current.filled ? '已填写' : '未填写' }}</small></span>
    </template>
    <ElOption v-for="product in products" :key="product.id" :value="product.id" :label="product.label">
      <span v-if="product.filled !== undefined" class="product-choice"><span>{{ product.label }}</span><small>{{ product.filled ? '已填写' : '未填写' }}</small></span>
      <span v-else>{{ product.label }}</span>
    </ElOption>
  </ElSelect>
  <strong v-else-if="products.length === 1" class="product-choice"><span>{{ products[0]!.label }}</span><small v-if="products[0]!.filled !== undefined">{{ products[0]!.filled ? '已填写' : '未填写' }}</small></strong>
</template>

<style scoped>
.sewing-product-select { width: 280px; max-width: 100%; }
.form-field .sewing-product-select { width: 100%; }
.product-choice { display: flex; align-items: center; justify-content: space-between; gap: 8px; min-width: 0; }
.product-choice > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.product-choice small { flex: none; font-size: 12px; font-weight: normal; color: var(--erp-color-text-secondary); }
</style>
