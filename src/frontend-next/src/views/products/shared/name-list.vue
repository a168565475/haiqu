<script setup lang="ts">
import { Delete } from '@element-plus/icons-vue';

export interface NameItem {
  id: string;
  name: string;
  /** 名称右侧的小字 */
  note?: string;
}

/** 左栏的品名清单：点名称打开，右侧图标删除整个品名 */
defineProps<{
  label: string;
  items: NameItem[];
  selectedId: string;
  loading: boolean;
  emptyText: string;
  selectDisabled: boolean;
  canDelete: boolean;
  deleteDisabled: boolean;
}>();
const emit = defineEmits<{ select: [id: string]; remove: [id: string] }>();
</script>

<template>
  <nav class="name-list" :aria-label="label" :aria-busy="loading" data-testid="name-list">
    <div v-for="item in items" :key="item.id" class="name-row" :class="{ 'is-active': item.id === selectedId }">
      <button
        type="button"
        class="name-select"
        :title="item.name"
        :data-name-id="item.id"
        :aria-current="item.id === selectedId ? 'true' : undefined"
        :disabled="selectDisabled"
        @click="emit('select', item.id)"
      >
        <span class="name-text ellipsis-text">{{ item.name }}</span>
        <span v-if="item.note" class="name-note">{{ item.note }}</span>
      </button>
      <button
        v-if="canDelete"
        type="button"
        class="name-delete"
        :aria-label="`删除品名${item.name}`"
        title="删除整个品名"
        :disabled="deleteDisabled"
        @click="emit('remove', item.id)"
      >
        <Delete aria-hidden="true" />
      </button>
    </div>
    <p v-if="loading" class="p-8px text-secondary" role="status">加载中…</p>
    <p v-else-if="!items.length && emptyText" class="p-8px text-secondary">{{ emptyText }}</p>
  </nav>
</template>

<style scoped lang="scss">
.name-list {
  min-height: 0;
  flex: 1;
  overflow-y: auto;
}

.name-row {
  display: flex;
  align-items: center;
  border-radius: var(--erp-radius-control);

  &:hover {
    background: var(--erp-color-hover);
  }

  &.is-active {
    color: var(--erp-color-selected-text);
    background: var(--erp-color-selected);
    font-weight: 600;
  }
}

.name-select {
  display: flex;
  min-width: 0;
  min-height: 34px;
  flex: 1;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 0 8px;
  text-align: left;
}

.name-text {
  min-width: 0;
}

.name-note {
  flex: none;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  font-weight: 400;
}

.name-delete {
  display: inline-flex;
  width: 28px;
  height: 28px;
  flex: none;
  align-items: center;
  justify-content: center;
  color: var(--erp-color-text-secondary);

  &:hover:not(:disabled) {
    color: var(--erp-color-danger);
  }

  svg {
    width: 14px;
    height: 14px;
  }
}
</style>
