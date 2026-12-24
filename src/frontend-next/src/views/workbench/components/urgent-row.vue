<script setup lang="ts">
/** 先办清单里的一行：晚了几天、哪张单、点单据看明细、右边直接去办 */
defineProps<{ tag: string; tone: 'late' | 'today' | 'normal'; title: string; note?: string }>();
const emit = defineEmits<{ open: [] }>();
defineSlots<{ default?: () => unknown; action?: () => unknown }>();
</script>

<template>
  <div class="priority-row">
    <span class="date-tag" :class="`is-${tone}`">{{ tag }}</span>
    <button type="button" class="open" @click="emit('open')">
      <span class="block truncate font-500" :title="title">{{ title }}</span>
      <small v-if="note" class="block truncate text-12px text-secondary">{{ note }}</small>
    </button>
    <slot />
    <slot name="action" />
  </div>
</template>

<style scoped lang="scss">
.priority-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding-right: 16px;
  padding-left: 16px;

  & + & {
    border-top: 1px solid var(--erp-color-border);
  }

  &:hover {
    background: var(--erp-color-hover);
  }
}

.open {
  min-width: 0;
  flex: 1;
  padding: 9px 0;
  color: inherit;
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.date-tag {
  width: 88px;
  flex: none;
  padding: 3px 0;
  border-radius: 4px;
  color: var(--erp-color-text-secondary);
  background: var(--erp-color-neutral-hover);
  font-weight: 500;
  text-align: center;

  &.is-late {
    color: var(--erp-color-danger);
    background: var(--erp-color-danger-soft);
  }

  &.is-today {
    color: var(--erp-color-warning);
    background: var(--erp-color-warning-soft);
  }
}
</style>
