<script setup lang="ts">
import type { AssistantTodoGroup } from '@/types/assistant';
import { usePageOpener } from '../use-page-opener';

/** 待办卡：只列、只带路，不能在这里办 */
defineProps<{ groups: AssistantTodoGroup[]; whose?: string }>();
const openPage = usePageOpener();
</script>

<template>
  <section class="todo-card" :aria-label="whose ? `${whose}的待办` : '我的待办'">
    <p v-if="whose" class="pt-10px text-13px text-secondary">{{ whose }}的待办</p>
    <div v-for="group in groups" :key="group.label" class="todo-group">
      <header class="flex items-center gap-8px">
        <strong class="font-600">{{ group.label }}</strong>
        <span class="text-secondary">{{ group.count }}</span>
        <ElButton
          v-if="group.path"
          link
          type="primary"
          class="ml-auto"
          :aria-label="`去办 ${group.label}`"
          @click="openPage(group.path, group.guide)"
        >
          去办
        </ElButton>
      </header>
      <ul v-if="group.rows.length" class="flex-col gap-4px">
        <!-- 没挂生产任务单的（例如安排的工作）没有单号，点内容打开 -->
        <li v-for="(row, index) in group.rows" :key="index" class="text-13px">
          <ElButton v-if="row.path" link type="primary" class="row-link" @click="openPage(row.path)">
            {{ row.number || row.title }}
          </ElButton>
          <template v-else>{{ row.number }}</template>
          <!-- 换行不会变成空格，隔开要自己写 -->
          <template v-if="row.number || !row.path">{{ ` ${row.title}` }}</template>
          <span v-if="row.note" class="text-secondary">{{ ` ${row.note}` }}</span>
        </li>
      </ul>
      <p v-if="group.rows.length && group.count > group.rows.length" class="text-12px text-secondary">
        还有 {{ group.count - group.rows.length }} 件{{ group.path ? '，点“去办”看全部' : '' }}
      </p>
      <p v-if="group.hint" class="text-13px text-secondary">{{ group.hint }}</p>
    </div>
  </section>
</template>

<style scoped lang="scss">
.todo-card {
  padding: 0 12px;
  border: 1px solid var(--erp-color-border-strong);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}

.todo-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 0;

  & + & {
    border-top: 1px solid var(--erp-color-border);
  }
}

.row-link {
  vertical-align: baseline;
}
</style>
