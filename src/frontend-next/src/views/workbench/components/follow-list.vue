<script setup lang="ts" generic="Key extends string">
import { ArrowRight } from '@element-plus/icons-vue';
import PagePanel from '@/components/page/page-panel.vue';
import { countText } from './todo-item';
import type { TodoItem } from './todo-item';

/** 次一级的跟进事项：一行一项 */
defineProps<{ title: string; items: Array<TodoItem<Key>>; note?: string }>();
const emit = defineEmits<{ select: [key: Key] }>();
</script>

<template>
  <PagePanel :title="title" flush>
    <button
      v-for="item in items"
      :key="item.key"
      type="button"
      class="follow-row"
      :data-key="item.key"
      :disabled="item.count == null"
      :title="item.tip"
      @click="emit('select', item.key)"
    >
      <span>{{ item.title }}</span>
      <strong class="ml-auto">{{ countText(item.count) }}</strong>
      <small>{{ item.count == null ? item.hint : item.unit }}</small>
      <ElIcon v-if="item.count != null" :size="12"><ArrowRight /></ElIcon>
    </button>
    <p v-if="note" class="reason px-16px py-8px text-12px text-secondary">{{ note }}</p>
  </PagePanel>
</template>

<style scoped lang="scss">
.follow-row {
  display: flex;
  width: 100%;
  min-height: 40px;
  align-items: center;
  gap: 6px;
  padding: 8px 16px;
  color: inherit;
  background: transparent;
  text-align: left;
  cursor: pointer;

  & + & {
    border-top: 1px solid var(--erp-color-border);
  }

  &:hover:not(:disabled) {
    background: var(--erp-color-hover);
  }

  &:focus-visible {
    outline-offset: -2px;
  }

  &:disabled {
    cursor: default;
  }

  strong {
    font-size: 15px;
    font-weight: 600;
  }

  small,
  .el-icon {
    color: var(--erp-color-text-secondary);
    font-size: 12px;
  }
}
</style>
