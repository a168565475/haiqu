<script setup lang="ts" generic="Value extends string">
/** 两三个选项的切换按钮：统计周期、车间、币种 */
defineProps<{ label: string; options: ReadonlyArray<{ value: Value; label: string }>; disabled?: boolean }>();
const current = defineModel<Value>({ required: true });
</script>

<template>
  <div class="option-switch" role="group" :aria-label="label">
    <button
      v-for="option in options"
      :key="option.value"
      type="button"
      :data-value="option.value"
      :aria-pressed="current === option.value"
      :disabled="disabled"
      @click="current = option.value"
    >
      {{ option.label }}
    </button>
  </div>
</template>

<style scoped lang="scss">
.option-switch {
  display: inline-flex;
  flex: none;
  padding: 2px;
  border-radius: var(--erp-radius-control);
  background: var(--erp-color-neutral-hover);

  button {
    height: 24px;
    padding: 0 10px;
    border-radius: var(--erp-radius-tag);
    color: var(--erp-color-text-secondary);
    background: transparent;
    font-size: 12px;
    white-space: nowrap;
    cursor: pointer;

    &:hover:not(:disabled) {
      color: var(--erp-color-text-primary);
    }

    &:disabled {
      cursor: default;
    }

    &[aria-pressed='true'] {
      color: var(--erp-color-selected-text);
      background: var(--erp-color-surface);
      box-shadow: 0 1px 2px rgb(0 21 41 / 12%);
      font-weight: 600;
    }
  }
}
</style>
