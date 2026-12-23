<script setup lang="ts">
import type { MaintenanceGroup, MaintenanceItem } from '../production-groups';

defineProps<{
  groups: Array<{ group: MaintenanceGroup; items: MaintenanceItem[] }>;
  selected: string;
  disabled: boolean;
}>();
const emit = defineEmits<{ select: [key: string] }>();
</script>

<template>
  <nav class="group-tabs" aria-label="生产维护分组">
    <strong class="mr-8px text-16px font-600">生产维护</strong>
    <button
      v-for="{ group, items } in groups"
      :key="group.key"
      type="button"
      :class="{ 'is-active': group.key === selected }"
      :aria-current="group.key === selected"
      :disabled="disabled"
      :data-group-key="group.key"
      @click="emit('select', group.key)"
    >
      <span>{{ group.label }}</span>
      <small>{{ items.length }} 个设置项</small>
    </button>
  </nav>
</template>

<style scoped lang="scss">
.group-tabs {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  padding: 8px 16px;
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
  box-shadow: 0 1px 2px rgb(0 21 41 / 6%);

  button {
    display: inline-flex;
    flex-direction: column;
    align-items: flex-start;
    padding: 4px 12px;
    border-radius: var(--erp-radius-control);
    background: transparent;
    line-height: 20px;

    &:hover {
      background: var(--erp-color-hover);
    }

    &.is-active {
      color: var(--erp-color-selected-text);
      background: var(--erp-color-selected);
      font-weight: 600;
    }
  }

  small {
    color: var(--erp-color-text-secondary);
    font-size: 12px;
    font-weight: 400;
    line-height: 16px;
  }
}
</style>
