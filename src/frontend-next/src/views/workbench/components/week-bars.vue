<script setup lang="ts">
import { computed } from 'vue';
import { shortDay } from './workbench-text';

/** 未来几天每天有几张单：柱子可以点，看当天的清单 */
const props = defineProps<{
  days: Array<{ date: string; count: number }>;
  today?: string;
  unit: string;
  /** 当前查看的那天 */
  active?: string;
}>();
const emit = defineEmits<{ select: [date: string] }>();

const tallest = computed(() => Math.max(1, ...props.days.map(day => day.count)));
</script>

<template>
  <div class="week-bars">
    <button
      v-for="day in days"
      :key="day.date"
      type="button"
      :aria-label="`${day.date}，${day.count} ${unit}`"
      :aria-pressed="active === undefined ? undefined : active === day.date"
      @click="emit('select', day.date)"
    >
      <b>{{ day.count }}</b>
      <span class="track" aria-hidden="true"><i :style="{ height: `${(day.count / tallest) * 100}%` }"></i></span>
      <span class="day">{{ day.date === today ? '今天' : shortDay(day.date) }}</span>
    </button>
  </div>
</template>

<style scoped lang="scss">
.week-bars {
  display: grid;
  grid-auto-columns: minmax(0, 1fr);
  grid-auto-flow: column;
  gap: 4px;

  button {
    display: grid;
    justify-items: center;
    gap: 4px;
    padding: 6px 0;
    border-radius: var(--erp-radius-control);
    color: inherit;
    background: transparent;
    cursor: pointer;

    &:hover {
      background: var(--erp-color-hover);
    }

    &[aria-pressed='true'] {
      background: var(--erp-color-selected);
    }
  }

  b {
    font-weight: 600;
  }

  .track {
    display: flex;
    width: 24px;
    height: 72px;
    align-items: flex-end;
    border-bottom: 1px solid var(--erp-color-border-strong);
  }

  i {
    width: 100%;
    border-radius: 3px 3px 0 0;
    background: var(--erp-color-brand);
  }

  .day {
    color: var(--erp-color-text-secondary);
    font-size: 12px;
  }
}
</style>
