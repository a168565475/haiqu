<script setup lang="ts">
import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { CircleCheck, Loading, MoreFilled, Warning } from '@element-plus/icons-vue';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import MarkdownText from '@/components/common/markdown-text.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { StatusTone } from '@/components/list/status-tone';
import type { AssistantTask, AssistantTaskStatus } from '@/types/assistant';

/** 转到后台慢慢做的活：做到第几步、停止，做完就在这里显示结果 */
const props = defineProps<{ task: AssistantTask; turnId: string }>();
const assistant = useAssistantStore();

const tones: Record<AssistantTaskStatus, StatusTone> = {
  QUEUED: 'waiting',
  RUNNING: 'waiting',
  DONE: 'done',
  STOPPED: 'neutral',
  FAILED: 'danger'
};
const done = computed(() => props.task.steps.filter(step => step.state !== 'WAITING').length);
/** 正在做的是第一个还没做的 */
const current = computed(() => (props.task.status === 'RUNNING' ? done.value : -1));
const headline = computed(() =>
  props.task.status === 'RUNNING' ? `处理中 ${done.value} / ${props.task.steps.length}` : props.task.status_label
);
const stopping = ref(false);

async function stop() {
  stopping.value = true;
  try {
    await assistant.stopTask(props.turnId, props.task.id);
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, { fallback: '没有停下来，请再试一次。' }));
  } finally {
    stopping.value = false;
  }
}
</script>

<template>
  <section class="task-card" aria-label="后台任务">
    <header class="flex flex-wrap items-center gap-8px">
      <strong class="font-600">后台任务</strong>
      <StatusTag :tone="tones[task.status]" :label="headline" />
      <ElButton v-if="task.active" link type="primary" class="ml-auto" :loading="stopping" @click="stop">停止</ElButton>
    </header>
    <p class="[overflow-wrap:anywhere] text-13px text-secondary">
      {{ task.goal }}
    </p>

    <details :open="task.active">
      <summary class="cursor-pointer text-13px text-secondary">一共 {{ task.steps.length }} 步</summary>
      <ol class="mt-6px flex-col gap-4px text-13px">
        <li v-for="(step, index) in task.steps" :key="index" class="flex items-start gap-6px">
          <ElIcon class="mt-3px flex-none" :class="{ 'text-success': step.state === 'DONE' }">
            <CircleCheck v-if="step.state === 'DONE'" />
            <Warning v-else-if="step.state === 'PART'" />
            <Loading v-else-if="index === current" class="is-loading" />
            <MoreFilled v-else />
          </ElIcon>
          <span class="[overflow-wrap:anywhere] min-w-0">
            {{ step.title }}{{ step.state === 'PART' ? '（没有查完）' : '' }}
          </span>
        </li>
      </ol>
    </details>

    <p v-if="task.active" class="text-13px text-secondary">可以先关掉页面，做完会发通知，结果就在这里。</p>
    <p v-if="task.error" class="text-13px" :class="task.status === 'FAILED' ? 'text-danger' : 'text-secondary'">
      {{ task.error }}
    </p>
    <MarkdownText v-if="task.answer" :source="task.answer" :links="task.links" />
  </section>
</template>

<style scoped lang="scss">
.task-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  border: 1px solid var(--erp-color-border-strong);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}
</style>
