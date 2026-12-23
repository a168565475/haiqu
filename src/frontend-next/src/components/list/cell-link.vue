<script setup lang="ts">
import type { RouteLocationRaw } from 'vue-router';

/** 编号列：点击进详情，支持右键在新标签页打开 */
defineProps<{ to: RouteLocationRaw; text: string }>();
</script>

<template>
  <RouterLink :to="to" class="cell-link" :title="text">{{ text }}</RouterLink>
</template>

<style scoped>
.cell-link {
  display: block;
  overflow: hidden;
  color: var(--erp-color-selected-text);
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.cell-link:hover {
  text-decoration: underline;
}

.cell-link:focus-visible {
  outline-offset: -2px;
}
</style>
