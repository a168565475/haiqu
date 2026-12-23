<script setup lang="ts">
import { nextTick } from 'vue';
import type { DailyTab } from '../use-daily-page';
import { tabs } from '../use-daily-page';

/** 日报页签：没有权限的停用；方向键、Home、End 只在可看的页签间移动 */
const props = defineProps<{ active: DailyTab['key']; canRead: (tab: DailyTab) => boolean }>();
const emit = defineEmits<{ select: [tab: DailyTab] }>();

function targetTab(key: string) {
  const allowed = tabs.filter(props.canRead);
  const index = allowed.findIndex(tab => tab.key === props.active);
  const targets: Record<string, number> = {
    ArrowLeft: (index - 1 + allowed.length) % allowed.length,
    ArrowRight: (index + 1) % allowed.length,
    Home: 0,
    End: allowed.length - 1
  };
  return allowed[targets[key]];
}

async function moveTab(event: KeyboardEvent) {
  const next = targetTab(event.key);
  if (!next) return;
  event.preventDefault();
  const list = event.currentTarget as HTMLElement;
  emit('select', next);
  await nextTick();
  list.querySelector<HTMLElement>(`#workshop-daily-tab-${next.key}`)?.focus();
}
</script>

<template>
  <div class="daily-tabs" role="tablist" aria-label="车间日报切换" @keydown="moveTab">
    <button
      v-for="tab in tabs"
      :id="`workshop-daily-tab-${tab.key}`"
      :key="tab.key"
      type="button"
      role="tab"
      aria-controls="workshop-daily-content"
      :aria-selected="active === tab.key"
      :tabindex="active === tab.key ? 0 : -1"
      :disabled="!canRead(tab)"
      @click="emit('select', tab)"
    >
      {{ tab.label }}
    </button>
  </div>
</template>

<style scoped lang="scss">
.daily-tabs {
  display: flex;
  gap: 24px;

  button {
    height: 32px;
    padding: 0 4px;
    border-bottom: 2px solid transparent;
    color: var(--erp-color-text-secondary);
    background: transparent;

    &:hover:not(:disabled) {
      color: var(--erp-color-text-primary);
    }

    &[aria-selected='true'] {
      border-bottom-color: var(--erp-color-brand);
      color: var(--erp-color-selected-text);
      font-weight: 600;
    }

    &:disabled {
      color: var(--erp-color-text-disabled);
      cursor: not-allowed;
    }
  }
}
</style>
