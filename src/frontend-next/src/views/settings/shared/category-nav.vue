<script setup lang="ts">
export interface NavItem {
  key: string;
  label: string;
  count?: number;
}

/** 资料维护页左侧的分类清单 */
defineProps<{ title: string; items: NavItem[]; selected: string; disabled?: boolean; emptyText?: string }>();
const emit = defineEmits<{ select: [key: string] }>();
</script>

<template>
  <nav class="category-nav" :aria-label="title">
    <h2 class="px-12px pb-8px text-14px font-600">{{ title }}</h2>
    <button
      v-for="item in items"
      :key="item.key"
      type="button"
      :class="{ 'is-active': item.key === selected }"
      :aria-current="item.key === selected"
      :disabled="disabled"
      :data-category="item.key"
      @click="emit('select', item.key)"
    >
      <span class="min-w-0 ellipsis-text">{{ item.label }}</span>
      <span v-if="item.count !== undefined" class="text-12px text-secondary">{{ item.count }}</span>
    </button>
    <p v-if="!items.length" class="px-12px text-secondary">{{ emptyText || '暂无分类' }}</p>
  </nav>
</template>

<style scoped lang="scss">
.category-nav {
  width: 200px;
  flex: none;
  padding: 16px 8px;
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
  box-shadow: 0 1px 2px rgb(0 21 41 / 6%);
  overflow-y: auto;

  button {
    display: flex;
    width: 100%;
    min-height: 36px;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 0 12px;
    border-radius: var(--erp-radius-control);
    background: transparent;
    text-align: left;

    &:hover {
      background: var(--erp-color-hover);
    }

    &.is-active {
      color: var(--erp-color-selected-text);
      background: var(--erp-color-selected);
      font-weight: 600;
    }
  }
}
</style>
