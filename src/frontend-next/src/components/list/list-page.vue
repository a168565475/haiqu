<script setup lang="ts">
import { vGlassSpotlight } from '@/directives/glassSpotlight';

/** 列表页外框：上面一块是搜索，下面一块是标题、按钮和表格 */
defineProps<{ title: string }>();
defineSlots<{ actions?: () => unknown; notice?: () => unknown; filters?: () => unknown; default: () => unknown }>();
</script>

<template>
  <section class="h-full min-h-0 flex-col gap-16px" :aria-label="title">
    <div v-if="$slots.filters" v-glass-spotlight class="list-card shrink-0"><slot name="filters" /></div>
    <div v-glass-spotlight class="list-card min-h-0 flex-col flex-1 overflow-hidden">
      <header class="min-h-62px flex shrink-0 flex-wrap items-center gap-12px px-20px pb-14px pt-16px">
        <h1 class="text-16px font-600 leading-24px">{{ title }}</h1>
        <div class="ml-auto flex flex-wrap gap-12px"><slot name="actions" /></div>
      </header>
      <div v-if="$slots.notice" class="list-notice"><slot name="notice" /></div>
      <slot />
    </div>
  </section>
</template>

<style scoped lang="scss">
.list-card {
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
  box-shadow: 0 1px 2px rgb(0 21 41 / 6%);

  :deep(.el-table .el-table__header th.el-table__cell) {
    height: 44px;
    color: var(--erp-color-text-primary);
  }
}

.list-notice {
  display: flex;
  flex: none;
  flex-direction: column;
  gap: 8px;
  padding: 0 20px 14px;

  // 提示都没有时插槽里只剩注释
  &:not(:has(> *)) {
    display: none;
  }
}
</style>
