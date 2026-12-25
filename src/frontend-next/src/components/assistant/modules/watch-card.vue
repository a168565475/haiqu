<script setup lang="ts">
import { ref } from 'vue';
import { ElMessage } from 'element-plus';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDate } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import { endingSoon, watchTones } from '@/components/assistant/watch-rules';
import type { AssistantWatch } from '@/types/assistant';

/** 替他盯着的一件事：盯什么、盯到哪天、取消；等到了就在这里写结果 */
const props = defineProps<{ item: AssistantWatch }>();
const assistant = useAssistantStore();
const working = ref(false);

async function change(what: 'stop' | 'renew') {
  working.value = true;
  try {
    await assistant.changeWatch(props.item.id, what);
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, { fallback: '没有办成，请再试一次。' }));
  } finally {
    working.value = false;
  }
}
</script>

<template>
  <section class="watch-card" aria-label="盯单">
    <header class="flex flex-wrap items-center gap-8px">
      <strong class="font-600">盯单</strong>
      <StatusTag :tone="watchTones[item.status]" :label="item.status_label" />
      <div v-if="item.active" class="ml-auto">
        <ElButton v-if="endingSoon(item)" link type="primary" :disabled="working" @click="change('renew')">
          再盯 30 天
        </ElButton>
        <ElButton link type="primary" :disabled="working" @click="change('stop')">不盯了</ElButton>
      </div>
    </header>
    <p class="[overflow-wrap:anywhere] text-13px">{{ item.result || item.what }}</p>
    <p v-if="item.active" class="text-13px text-secondary">
      盯到 {{ formatDate(item.expires_at) }}，等到了在 ERP 里通知你一次。
    </p>
  </section>
</template>

<style scoped lang="scss">
.watch-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  border: 1px solid var(--erp-color-border-strong);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}
</style>
