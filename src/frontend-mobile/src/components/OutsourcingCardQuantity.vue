<script setup lang="ts">
import type { OutsourcingQuantityItem } from '@/types/outsourcingMobile'
import { displayQuantity } from '@/utils/planDisplay'

defineProps<{ items?: OutsourcingQuantityItem[] }>()
</script>

<template>
  <template v-if="items?.length">
    <template v-for="(item, index) in items" :key="index">
      <template v-if="index"> / </template><span class="quantity-unit"><span class="amount">{{ displayQuantity(item.quantity) }}</span><span v-if="item.unit" class="unit">{{ ' ' + item.unit }}</span></span>
    </template>
  </template>
  <template v-else>{{ items ? '0' : '—' }}</template>
</template>

<style scoped>
.quantity-unit { display: inline-flex; max-width: 100%; align-items: flex-end; vertical-align: bottom; }
.amount { min-width: 0; overflow-wrap: anywhere; }
.unit { flex: none; white-space: pre; }
</style>
