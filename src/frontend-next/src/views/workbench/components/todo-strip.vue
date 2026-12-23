<script setup lang="ts" generic="Key extends string">
import PagePanel from '@/components/page/page-panel.vue';
import { countText } from './todo-item';
import type { TodoItem } from './todo-item';

/** 工作台第一行：今天要处理的几类事，点数字看对应清单 */
defineProps<{ title: string; items: Array<TodoItem<Key>>; note?: string }>();
const emit = defineEmits<{ select: [key: Key] }>();
</script>

<template>
  <PagePanel :title="title" :note="note" flush>
    <div class="todo-strip">
      <button
        v-for="item in items"
        :key="item.key"
        type="button"
        class="todo"
        :data-key="item.key"
        :disabled="item.disabled ?? item.count == null"
        :aria-pressed="item.pressed"
        :title="item.tip"
        @click="emit('select', item.key)"
      >
        <span class="todo-title">{{ item.title }}</span>
        <span class="flex items-baseline gap-4px">
          <strong :class="item.count ? item.tone : undefined">{{ countText(item.count) }}</strong>
          <small v-if="item.count != null">{{ item.unit }}</small>
        </span>
        <small v-if="item.hint" class="hint">{{ item.hint }}</small>
      </button>
    </div>
  </PagePanel>
</template>

<style scoped lang="scss">
.todo-strip {
  display: grid;
  // 列数随宽度自动变化；最左一列的分隔线被外框裁掉
  grid-template-columns: repeat(auto-fit, minmax(132px, 1fr));
  overflow: hidden;
}

.todo {
  display: grid;
  align-content: start;
  gap: 2px;
  margin-left: -1px;
  padding: 12px 16px;
  border-left: 1px solid var(--erp-color-border);
  color: inherit;
  background: transparent;
  text-align: left;
  cursor: pointer;

  &:hover:not(:disabled) {
    background: var(--erp-color-hover);
  }

  &:focus-visible {
    outline-offset: -2px;
  }

  &:disabled {
    cursor: default;
  }

  &[aria-pressed='true'] {
    background: var(--erp-color-selected);
    box-shadow: inset 0 -2px var(--erp-color-brand);
  }

  strong {
    font-size: 26px;
    font-weight: 600;
    line-height: 34px;

    &.danger {
      color: var(--erp-color-danger);
    }

    &.warning {
      color: var(--erp-color-warning);
    }
  }

  small {
    color: var(--erp-color-text-secondary);
    font-size: 12px;
  }
}

.todo-title {
  font-weight: 500;
}
</style>
