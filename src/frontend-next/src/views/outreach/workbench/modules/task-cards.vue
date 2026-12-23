<script setup lang="ts">
import StatusTag from '@/components/list/status-tag.vue';
import type { WorkTask } from '../workbench-display';

/** 今天的三件事，按先后顺序做：回信 → 审核 → 开发新客户 */
defineProps<{ tasks: WorkTask[] }>();
const emit = defineEmits<{ open: [task: WorkTask] }>();
</script>

<template>
  <ol class="grid grid-cols-3 gap-12px" aria-label="今天的任务">
    <li
      v-for="(task, index) in tasks"
      :key="task.key"
      class="min-w-0 flex-y-center gap-12px border-1 border-line rounded-8px border-solid bg-surface px-16px py-12px"
      :data-task="task.key"
    >
      <div class="min-w-0 flex-1">
        <p class="text-secondary">{{ index + 1 }}. {{ task.title }}</p>
        <p class="flex flex-wrap items-baseline gap-x-6px">
          <strong class="text-28px font-600 leading-36px" :class="{ 'text-secondary': !task.count }">
            {{ task.count }}
          </strong>
          <span>{{ task.unit }}</span>
          <StatusTag v-if="task.hot" class="self-center" tone="waiting" :label="task.note" />
          <span v-else class="text-secondary">{{ task.note }}</span>
        </p>
      </div>
      <ElButton v-if="task.count" :type="index === 0 || task.hot ? 'primary' : undefined" @click="emit('open', task)">
        {{ task.action }}
      </ElButton>
      <StatusTag v-else tone="done" label="已完成" />
    </li>
  </ol>
</template>
