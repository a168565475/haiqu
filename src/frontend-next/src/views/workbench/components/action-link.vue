<script setup lang="ts">
import type { RouteLocationRaw } from 'vue-router';

/** 直接去办的入口；text 用在表格操作列里，和“查看”并排 */
defineProps<{ to: RouteLocationRaw; label: string; subject: string; text?: boolean }>();
</script>

<template>
  <RouterLink class="handle-link" :class="{ 'is-text': text }" :to="to" :aria-label="`${label} ${subject}`" @click.stop>
    {{ label }}
  </RouterLink>
</template>

<style scoped lang="scss">
.handle-link {
  flex: none;
  padding: 0 14px;
  border: 1px solid var(--erp-color-brand-light-5);
  border-radius: 4px;
  color: var(--erp-color-brand);
  background: var(--erp-color-surface);
  font-weight: 500;
  line-height: 30px;

  &:hover {
    border-color: var(--erp-color-brand);
    color: #fff;
    background: var(--erp-color-brand);
  }
}

// 表格操作列里和“查看”并排，用文字链接
.handle-link.is-text {
  padding: 0;
  border: 0;
  background: transparent;
  line-height: inherit;

  &:hover {
    color: var(--erp-color-brand-hover);
    background: transparent;
  }
}

html.dark .handle-link:not(:hover) {
  color: var(--erp-color-brand-light-3);
}
</style>
