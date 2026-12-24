<script setup lang="ts">
import type { AssistantTodoGroup } from '@/types/assistant';
import { usePageOpener } from '../use-page-opener';

/** 待办卡：只列、只带路，不能在这里办 */
defineProps<{ groups: AssistantTodoGroup[] }>();
const openPage = usePageOpener();
</script>

<template>
  <section class="todo-card" aria-label="我的待办">
    <div v-for="group in groups" :key="group.label" class="todo-group">
      <header class="flex items-center gap-8px">
        <strong class="font-600">{{ group.label }}</strong>
        <span class="text-secondary">{{ group.count }}</span>
        <ElButton link type="primary" class="ml-auto" :aria-label="`去办 ${group.label}`" @click="openPage(group.path)">
          去办
        </ElButton>
      </header>
      <ul v-if="group.rows.length" class="flex-col gap-4px">
        <li v-for="row in group.rows" :key="row.number + row.title" class="text-13px">
          <ElButton v-if="row.path" link type="primary" class="row-link" @click="openPage(row.path)">
            {{ row.number }}
          </ElButton>
          <template v-else>{{ row.number }}</template>
          {{ row.title }}
          <span v-if="row.note" class="text-secondary">{{ row.note }}</span>
        </li>
      </ul>
      <p v-if="group.rows.length && group.count > group.rows.length" class="text-12px text-secondary">
        还有 {{ group.count - group.rows.length }} 件，点“去办”看全部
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
