<script setup lang="ts">
/** 一排能点的短句：打开时的快捷指令、答完以后的下一步 */
defineProps<{ items: { key: string; title: string }[]; disabled?: boolean }>();
defineEmits<{ pick: [key: string] }>();
</script>

<template>
  <div class="flex flex-wrap gap-8px">
    <button
      v-for="item in items"
      :key="item.key"
      type="button"
      class="chip"
      :disabled="disabled"
      @click="$emit('pick', item.key)"
    >
      {{ item.title }}
    </button>
  </div>
</template>

<style scoped lang="scss">
.chip {
  min-height: 32px;
  padding: 4px 12px;
  border: 1px solid var(--erp-color-border-strong);
  border-radius: var(--erp-radius-control);
  background: var(--erp-color-surface);
  color: var(--erp-color-text-primary);
  font-size: 13px;

  &:hover:not(:disabled) {
    border-color: var(--erp-color-brand);
    color: var(--erp-color-brand);
  }

  &:disabled {
    color: var(--erp-color-text-secondary);
    cursor: default;
  }

  &:focus-visible {
    outline: 2px solid var(--erp-color-focus);
    outline-offset: 2px;
  }
}
</style>
