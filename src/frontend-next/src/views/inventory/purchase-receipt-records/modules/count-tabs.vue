<script setup lang="ts" generic="Value extends string">
/** 带数量的切换按钮；数量没读到时不显示，不能写成 0 */
defineProps<{
  label: string;
  modelValue: Value;
  options: Array<{ value: Value; label: string; count?: number; note?: string }>;
}>();
const emit = defineEmits<{ change: [value: Value] }>();
</script>

<template>
  <div class="count-tabs" role="group" :aria-label="label">
    <button
      v-for="option in options"
      :key="option.value"
      type="button"
      :class="{ 'is-active': option.value === modelValue }"
      :aria-pressed="option.value === modelValue"
      :aria-label="option.label"
      :aria-describedby="`tab-count-${option.value}`"
      @click="emit('change', option.value)"
    >
      {{ option.label }}
      <span
        v-if="option.count !== undefined"
        :id="`tab-count-${option.value}`"
        class="receipt-count"
        :class="{ 'has-count': option.count }"
        :title="option.note ? `${option.note} ${option.count} 单` : `${option.count} 单`"
      >
        {{ option.count }}
      </span>
    </button>
  </div>
</template>

<style scoped lang="scss">
.count-tabs {
  display: inline-flex;
  gap: 4px;

  button {
    display: inline-flex;
    height: 32px;
    align-items: center;
    gap: 6px;
    padding: 0 12px;
    border-radius: var(--erp-radius-control);
    color: var(--erp-color-text-secondary);
    background: transparent;

    &:hover {
      background: var(--erp-color-hover);
    }

    &.is-active {
      color: var(--erp-color-selected-text);
      background: var(--erp-color-selected);
      font-weight: 500;
    }
  }
}

.receipt-count {
  min-width: 18px;
  padding: 0 5px;
  border-radius: 9px;
  color: var(--erp-status-neutral-text);
  background: var(--erp-status-neutral-background);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  line-height: 18px;
  text-align: center;

  &.has-count {
    color: var(--erp-color-warning);
    background: var(--erp-color-warning-soft);
  }
}
</style>
