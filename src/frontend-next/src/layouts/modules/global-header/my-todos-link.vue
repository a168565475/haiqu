<script setup lang="ts">
import { computed } from 'vue';
import { Tickets } from '@element-plus/icons-vue';
import { useMyTodosStore } from '@/store/modules/my-todos';

const todos = useMyTodosStore();
const label = computed(() => (todos.count ? `我的待办，${todos.count} 件` : '我的待办'));
</script>

<template>
  <RouterLink :to="{ name: 'my-todos' }" class="my-todos-link" active-class="is-open" :aria-label="label">
    <ElIcon :size="18"><Tickets /></ElIcon>
    <span>我的待办</span>
    <span v-if="todos.count" class="count">{{ todos.count > 99 ? '99+' : todos.count }}</span>
  </RouterLink>
</template>

<style scoped lang="scss">
.my-todos-link {
  display: flex;
  flex: none;
  align-items: center;
  gap: 6px;
  height: 36px;
  padding: 0 10px;
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-text-primary);
  font-size: 14px;

  &:hover {
    background: var(--erp-color-neutral-hover);
  }

  &.is-open {
    background: var(--erp-color-selected);
    color: var(--erp-color-selected-text);
  }
}

/* 和菜单角标一个样子 */
.count {
  min-width: 20px;
  padding: 0 6px;
  border-radius: 10px;
  color: #fff;
  background: var(--erp-color-danger);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  line-height: 20px;
  text-align: center;
}
</style>
