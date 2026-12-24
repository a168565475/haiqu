<script setup lang="ts">
import { ElMessage, ElMessageBox } from 'element-plus';
import { Delete } from '@element-plus/icons-vue';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import { formatDateTime } from '@/utils/format';
import type { AssistantConversation } from '@/types/assistant';

const assistant = useAssistantStore();

async function remove(item: AssistantConversation) {
  try {
    await ElMessageBox.confirm(`删除“${item.title}”？删除后找不回来。`, '删除对话', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消'
    });
  } catch {
    return;
  }
  try {
    await assistant.removeConversation(item.id);
  } catch (error) {
    ElMessage.error(apiErrorMessage(error, { fallback: '没有删除成功，请再试一次。' }));
  }
}
</script>

<template>
  <div class="min-h-0 flex-1 overflow-auto p-8px" :aria-busy="assistant.loading">
    <ul v-if="assistant.conversations.length">
      <li v-for="item in assistant.conversations" :key="item.id" class="row">
        <button type="button" class="row-main" @click="assistant.openConversation(item.id)">
          <span class="ellipsis-text">{{ item.title }}</span>
          <span class="text-12px text-secondary">
            {{ formatDateTime(item.last_turn_at) }}{{ item.active ? ' · 正在回答' : '' }}
          </span>
        </button>
        <ElButton text :icon="Delete" :aria-label="`删除 ${item.title}`" title="删除" @click="remove(item)" />
      </li>
    </ul>
    <div v-else-if="assistant.errorText" class="flex-col items-center gap-8px py-32px">
      <p class="text-danger">{{ assistant.errorText }}</p>
      <ElButton @click="assistant.loadConversations()">重试</ElButton>
    </div>
    <p v-else class="py-32px text-center text-secondary">{{ assistant.loading ? '正在加载…' : '还没有对话' }}</p>
  </div>
</template>

<style scoped lang="scss">
.row {
  display: flex;
  align-items: center;
  gap: 4px;
  padding-right: 4px;
  border-radius: 5px;

  &:hover {
    background: var(--erp-color-hover);
  }
}

.row-main {
  display: flex;
  min-width: 0;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  padding: 8px;
  text-align: left;
}
</style>
