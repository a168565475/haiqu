<script setup lang="ts">
defineProps<{ label: string; count: number }>()
</script>

<template>
  <span class="product-list-summary">
    <span class="product-list-summary__label">{{ label }}</span>
    <ElTag v-if="count > 1" size="small" type="primary" effect="light" disable-transitions class="product-list-summary__count">
      +{{ count - 1 }}
    </ElTag>
  </span>
</template>

<style scoped>
.product-list-summary {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  min-width: 0;
  max-width: 100%;
  font-size: 14px;
  line-height: 20px;
}
.product-list-summary__label {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.product-list-summary__count {
  flex: none;
  margin-inline-start: auto;
  font-size: 14px;
  font-weight: 600;
}
</style>
