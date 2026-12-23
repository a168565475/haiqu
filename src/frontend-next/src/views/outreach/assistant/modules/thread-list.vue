<script setup lang="ts">
import { Plus } from '@element-plus/icons-vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { AssistantScenario, AssistantThread } from '@/types/outreach';
import { isBusy } from '../assistant-display';

defineProps<{
  threads: AssistantThread[];
  activeId?: string;
  scenarios: Record<string, AssistantScenario>;
  canAsk: boolean;
}>();
const emit = defineEmits<{ open: [id: string]; create: [] }>();
</script>

<template>
  <aside
    class="min-h-0 flex-col gap-8px border-1 border-line rounded-8px border-solid bg-surface p-12px"
    aria-label="对话记录"
  >
    <ElButton v-if="canAsk" class="w-full shrink-0" type="primary" :icon="Plus" @click="emit('create')">
      新对话
    </ElButton>
    <ul v-if="threads.length" class="min-h-0 flex-1 overflow-auto">
      <li v-for="thread in threads" :key="thread.id">
        <button
          type="button"
          class="thread"
          :class="{ 'is-active': thread.id === activeId }"
          :aria-current="thread.id === activeId"
          @click="emit('open', thread.id)"
        >
          <span class="block ellipsis-text" :title="thread.title">{{ thread.title }}</span>
          <span class="min-h-20px flex-y-center gap-6px text-12px text-secondary">
            <span class="min-w-0 flex-1 ellipsis-text">
              {{ scenarios[thread.scenario]?.title || thread.scenario }}
            </span>
            <StatusTag v-if="isBusy(thread.last_status)" tone="active" label="回答中" />
            <StatusTag v-else-if="thread.last_status === 'FAILED'" tone="danger" label="没答完" />
          </span>
        </button>
      </li>
    </ul>
    <p v-else class="py-24px text-center text-secondary">暂无对话</p>
  </aside>
</template>

<style scoped lang="scss">
.thread {
  width: 100%;
  padding: 7px 10px;
  border-radius: 6px;
  text-align: left;

  &:hover {
    background: var(--erp-color-hover);
  }

  &.is-active {
    background: var(--erp-color-selected);
    color: var(--erp-color-selected-text);
  }
}
</style>
