<script setup lang="ts">
import { computed } from 'vue';

/** 左侧部门和车间、右侧内容。没有人的部门不显示 */
const props = defineProps<{ options: Array<{ id: string; label: string; depth: number; count: number }> }>();
const selected = defineModel<string>({ required: true });
defineSlots<{ default: () => unknown }>();

const visibleOptions = computed(() => props.options.filter(item => item.id === 'all' || item.count > 0));
</script>

<template>
  <div class="department-layout">
    <nav aria-label="部门架构">
      <button
        v-for="item in visibleOptions"
        :key="item.id"
        type="button"
        :style="{ paddingLeft: `${12 + item.depth * 14}px` }"
        :aria-pressed="selected === item.id"
        :aria-label="`${item.label}，${item.count} 人`"
        :title="item.label"
        @click="selected = item.id"
      >
        <span class="truncate">{{ item.label }}</span>
        <small>{{ item.count }}</small>
      </button>
    </nav>
    <div class="min-h-0 min-w-0 flex-col"><slot /></div>
  </div>
</template>

<style scoped lang="scss">
.department-layout {
  display: grid;
  flex: 1;
  min-height: 0;
  border-top: 1px solid var(--erp-color-border);
  grid-template-columns: 168px minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
}

nav {
  overflow: auto;
  padding: 8px;
  border-right: 1px solid var(--erp-color-border);
}

button {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  height: 32px;
  padding-right: 10px;
  border-radius: var(--erp-radius-control);
  background: transparent;
  text-align: left;

  &:hover {
    background: var(--erp-color-hover);
  }

  &[aria-pressed='true'] {
    color: var(--erp-color-selected-text);
    background: var(--erp-color-selected);
    font-weight: 600;
  }
}

small {
  margin-left: auto;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
</style>
