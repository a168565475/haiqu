<script setup lang="ts">
/** 列表顶上的一行提示：要办的事还没有单据，列表里看不到，点开单独列出 */
defineProps<{ text: string }>();
const emit = defineEmits<{ open: [] }>();
</script>

<template>
  <div class="todo-notice" role="status">
    <span>{{ text }}</span>
    <ElButton link type="primary" @click="emit('open')">查看</ElButton>
  </div>
</template>

<style scoped>
.todo-notice {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 16px;
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-danger);
  background: var(--erp-color-danger-soft);
}
</style>
