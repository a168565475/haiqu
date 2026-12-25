<script setup lang="ts">
import { ref } from 'vue';
import { ElMessage } from 'element-plus';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import type { AssistantSchedule } from '@/types/assistant';

/** 到点报一次的：报什么、什么时候、下一次、取消 */
const props = defineProps<{ item: AssistantSchedule }>();
const assistant = useAssistantStore();
const working = ref(false);

async function stop() {
  working.value = true;
  try {
    await assistant.stopSchedule(props.item.id);
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, { fallback: '没有办成，请再试一次。' }));
  } finally {
    working.value = false;
  }
}
</script>

<template>
  <section class="schedule-card" aria-label="定时报">
    <header class="flex flex-wrap items-center gap-8px">
      <strong class="font-600">定时报</strong>
      <StatusTag :tone="item.active ? 'done' : 'neutral'" :label="item.active ? '在用' : '停了'" />
      <ElButton v-if="item.active" link type="primary" class="ml-auto" :disabled="working" @click="stop">
        不报了
      </ElButton>
    </header>
    <p class="text-13px">{{ item.label }}，{{ item.when }}</p>
    <p v-if="item.active" class="text-13px text-secondary">
      下一次 {{ formatDateTime(item.next_at) }}，到点在 ERP 里通知你。
    </p>
    <p v-else-if="item.stopped_why" class="text-13px text-secondary">{{ item.stopped_why }}</p>
  </section>
</template>

<style scoped lang="scss">
.schedule-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  border: 1px solid var(--erp-color-border-strong);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}
</style>
