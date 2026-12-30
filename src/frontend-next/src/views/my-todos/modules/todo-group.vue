<script setup lang="ts">
import type { MyTodoGroup } from '@/types/myTodos';
import PagePanel from '@/components/page/page-panel.vue';

/** 一类待办：最急的几条，一行一条；点单号打开那一张 */
defineProps<{ group: MyTodoGroup }>();
</script>

<template>
  <PagePanel :title="group.label" :note="`${group.count} 件`" :flush="group.rows.length > 0">
    <template #actions>
      <RouterLink :to="group.path" class="link" :aria-label="`去办 ${group.label}`">去办</RouterLink>
    </template>
    <ul v-if="group.rows.length">
      <!-- 没挂生产任务单的（例如安排的工作）没有单号，点内容打开 -->
      <li v-for="(row, index) in group.rows" :key="index">
        <RouterLink v-if="row.path" :to="row.path" class="link flex-none">{{ row.number || row.title }}</RouterLink>
        <span v-else-if="row.number" class="flex-none">{{ row.number }}</span>
        <span v-if="row.number || !row.path" class="title" :title="row.title">{{ row.title }}</span>
        <span class="ml-auto flex-none text-secondary">{{ row.note }}</span>
      </li>
      <li v-if="group.count > group.rows.length" class="text-secondary">
        还有 {{ group.count - group.rows.length }} 件
      </li>
    </ul>
  </PagePanel>
</template>

<style scoped lang="scss">
li {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 40px;
  padding: 4px 16px;

  & + & {
    border-top: 1px solid var(--erp-color-border);
  }
}

.title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.link {
  color: var(--erp-color-selected-text);
  font-weight: 500;

  &:hover {
    text-decoration: underline;
  }
}
</style>
