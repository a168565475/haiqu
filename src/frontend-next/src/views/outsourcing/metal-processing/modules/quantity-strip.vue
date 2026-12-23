<script setup lang="ts">
/** 一排数量，便于横向核对 */
defineProps<{ items: Array<{ label: string; value?: number | string | null }> }>();
</script>

<template>
  <dl class="flex flex-wrap border-1 border-line rounded-6px border-solid">
    <div v-for="item in items" :key="item.label" class="quantity min-w-96px flex-1 px-12px py-8px">
      <dt class="text-12px text-secondary">{{ item.label }}</dt>
      <dd class="text-16px font-600 leading-24px">{{ item.value ?? '—' }}</dd>
    </div>
  </dl>
</template>

<style scoped>
.quantity:not(:first-child) {
  border-left: 1px solid var(--erp-color-border);
}
</style>
