<script setup lang="ts">
import { ChatDotRound } from '@element-plus/icons-vue';
import { useAssistantStore } from '@/store/modules/assistant';

const assistant = useAssistantStore();
</script>

<template>
  <button
    v-if="assistant.visible"
    type="button"
    class="assistant-button"
    :class="{ 'is-open': assistant.opened }"
    :aria-expanded="assistant.opened"
    aria-controls="assistant-panel"
    :title="assistant.opened ? '收起智能体' : '打开智能体'"
    @click="assistant.opened = !assistant.opened"
  >
    <ElIcon :size="18"><ChatDotRound /></ElIcon>
    <span>智能体</span>
  </button>
</template>

<style scoped lang="scss">
.assistant-button {
  display: flex;
  flex: none;
  align-items: center;
  gap: 6px;
  height: 36px;
  padding: 0 10px;
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-text-primary);
  font-size: 14px;

  &:hover {
    background: var(--erp-color-neutral-hover);
  }

  &.is-open {
    background: var(--erp-color-selected);
    color: var(--erp-color-selected-text);
  }
}
</style>
