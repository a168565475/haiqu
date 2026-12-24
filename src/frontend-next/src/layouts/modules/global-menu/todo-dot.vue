<script setup lang="ts">
import type { MenuItem } from '@/config/sidebarMenu';
import { useMenuTodos } from '../../use-menu-todos';

/** 一级菜单的小红点：里面有要办的事，具体几件看二级菜单 */
defineProps<{ module: MenuItem }>();
const { hasTodo } = useMenuTodos();
</script>

<template>
  <span v-if="hasTodo(module)" class="todo-dot" title="有要办的事"></span>
</template>

<style scoped>
.todo-dot {
  width: 8px;
  height: 8px;
  flex: none;
  border-radius: 50%;
  background: var(--erp-color-badge);
}
</style>
