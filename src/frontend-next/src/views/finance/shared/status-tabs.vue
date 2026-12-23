<script setup lang="ts" generic="Key extends string">
import { computed } from 'vue';

/** 按状态切换列表，右上角小字是各状态的单据数 */
const props = defineProps<{
  items: Record<Key, string>;
  counts?: Partial<Record<Key, number>>;
  label: string;
  disabled?: boolean;
}>();
const active = defineModel<Key>({ required: true });
const tabs = computed(() =>
  (Object.keys(props.items) as Key[]).map(key => ({ key, text: props.items[key], count: props.counts?.[key] }))
);
</script>

<template>
  <nav class="flex shrink-0 flex-wrap gap-6px px-20px pb-12px" :aria-label="label">
    <button
      v-for="{ key, text, count } in tabs"
      :key="key"
      type="button"
      class="status-tab"
      :aria-pressed="active === key"
      :disabled="disabled"
      @click="active = key"
    >
      <span>{{ text }}</span>
      <b v-if="count" class="font-500 tabular-nums">{{ count }}</b>
    </button>
  </nav>
</template>

<style scoped lang="scss">
.status-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 30px;
  padding: 0 12px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-control);
  color: var(--erp-color-text-secondary);
  background: var(--erp-color-surface);

  &:hover {
    color: var(--erp-color-selected-text);
  }

  &[aria-pressed='true'] {
    border-color: var(--erp-color-brand);
    color: var(--erp-color-selected-text);
    background: var(--erp-color-selected);
    font-weight: 500;
  }

  &:focus-visible {
    outline: 2px solid var(--erp-color-focus);
    outline-offset: 2px;
  }
}
</style>
