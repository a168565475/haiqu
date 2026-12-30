<script setup lang="ts">
/** 左侧竖排名单：部门、角色、团队共用 */
defineProps<{
  title: string;
  items: Array<{ id: string; name: string; note?: string | number; depth?: number }>;
  current: string;
  emptyText?: string;
}>();
const emit = defineEmits<{ select: [id: string] }>();
defineSlots<{ actions?: () => unknown; search?: () => unknown; footer?: () => unknown }>();
</script>

<template>
  <aside class="role-list" :aria-label="title">
    <header class="min-h-44px flex-y-center justify-between px-12px">
      <h2 class="text-14px font-600">{{ title }}</h2>
      <slot name="actions" />
    </header>
    <div v-if="$slots.search" class="px-8px pb-8px"><slot name="search" /></div>
    <div class="min-h-0 flex-1 overflow-auto px-8px">
      <button
        v-for="item in items"
        :key="item.id"
        type="button"
        class="role-item"
        :class="{ current: item.id === current }"
        :style="{ paddingLeft: `${12 + (item.depth ?? 0) * 16}px` }"
        :aria-pressed="item.id === current"
        @click="emit('select', item.id)"
      >
        <span class="min-w-0 ellipsis-text" :title="item.name">{{ item.name }}</span>
        <small class="ml-auto shrink-0 text-secondary">{{ item.note }}</small>
      </button>
      <p v-if="!items.length" class="p-12px text-secondary">{{ emptyText }}</p>
    </div>
    <footer v-if="$slots.footer" class="border-t-1 border-line border-solid p-12px text-12px text-secondary">
      <slot name="footer" />
    </footer>
  </aside>
</template>

<style scoped lang="scss">
.role-list {
  display: flex;
  min-height: 0;
  flex-direction: column;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}

.role-item {
  display: flex;
  width: 100%;
  min-height: 34px;
  align-items: center;
  gap: 8px;
  padding: 0 12px;
  border-radius: var(--erp-radius-control);
  margin-bottom: 2px;
  color: var(--erp-color-text-primary);
  background: transparent;
  text-align: left;

  &:hover {
    background: var(--erp-color-hover);
  }

  &.current {
    color: var(--erp-color-selected-text);
    background: var(--erp-color-selected);
    font-weight: 600;
  }
}
</style>
