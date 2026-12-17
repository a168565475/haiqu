<script setup lang="ts">
import ReceiptQuantityInput from './ReceiptQuantityInput.vue'

const count = defineModel<string>({ required: true })
defineProps<{ disabled: boolean; error: string; hint?: string }>()
</script>

<template>
  <ReceiptQuantityInput v-model="count" class="d1-set-input" inputmode="numeric" enterkeyhint="next"
    placeholder="订单套数" aria-label="订单套数" :title="error ? undefined : hint || '按订单套数和单个用量填写本次入库数量'"
    :disabled="disabled" :error="error">
    <template #suffix><span v-if="count" class="d1-unit">套</span></template>
  </ReceiptQuantityInput>
</template>
