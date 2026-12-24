<script setup lang="ts">
import { computed, useId } from 'vue';
import { smoothArea, smoothLine, trendPoints } from './trend-path';
import { shortDay } from './workbench-text';

/** 未来几天每天有几张单的走势；每一天都可以点，看当天的清单 */
const props = defineProps<{
  days: Array<{ date: string; count: number }>;
  today?: string;
  unit: string;
  /** 当前查看的那天 */
  active?: string;
}>();
const emit = defineEmits<{ select: [date: string] }>();

const gradient = `trend-${useId()}`;
const points = computed(() => trendPoints(props.days.map(day => day.count)));
const empty = computed(() => props.days.every(day => !day.count));
</script>

<template>
  <div class="week-trend" :class="{ 'is-empty': empty }">
    <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
      <defs>
        <linearGradient :id="gradient" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="var(--erp-color-brand)" stop-opacity="0.28" />
          <stop offset="1" stop-color="var(--erp-color-brand)" stop-opacity="0" />
        </linearGradient>
      </defs>
      <path v-if="!empty" :d="smoothArea(points)" :fill="`url(#${gradient})`" />
      <path class="line" :d="smoothLine(points)" />
    </svg>
    <button
      v-for="(day, index) in days"
      :key="day.date"
      type="button"
      :class="{ 'is-zero': !day.count }"
      :aria-label="`${day.date}，${day.count} ${unit}`"
      :aria-pressed="active === undefined ? undefined : active === day.date"
      @click="emit('select', day.date)"
    >
      <span class="plot" aria-hidden="true">
        <span class="point" :style="{ top: `${points[index].y}%` }">
          <b>{{ day.count }}</b>
        </span>
      </span>
      <span class="day">{{ day.date === today ? '今天' : shortDay(day.date) }}</span>
    </button>
  </div>
</template>

<style scoped lang="scss">
.week-trend {
  --plot: 128px;

  position: relative;
  display: grid;
  grid-auto-columns: minmax(0, 1fr);
  grid-auto-flow: column;
}

svg {
  position: absolute;
  top: 0;
  left: 0;
  width: 100%;
  height: var(--plot);
  overflow: visible;
  pointer-events: none;
  animation: reveal 0.7s ease-out;
}

// 一张都没有时不留大片空白
.week-trend.is-empty {
  --plot: 48px;
}

.line {
  fill: none;
  stroke: var(--erp-color-brand);
  stroke-linecap: round;
  stroke-width: 2.5px;
  vector-effect: non-scaling-stroke;
}

.is-empty .line {
  stroke: var(--erp-color-border-strong);
  stroke-width: 1.5px;
}

button {
  padding: 0 0 6px;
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

  &:focus-visible {
    outline-offset: -2px;
  }
}

.plot {
  position: relative;
  display: block;
  height: var(--plot);
}

.point {
  position: absolute;
  z-index: 1;
  left: 50%;
  width: 10px;
  height: 10px;
  margin: -5px 0 0 -5px;
  border: 2px solid var(--erp-color-surface);
  border-radius: 50%;
  background: var(--erp-color-brand);

  b {
    position: absolute;
    bottom: 10px;
    left: 50%;
    font-size: 15px;
    font-weight: 600;
    line-height: 20px;
    transform: translateX(-50%);
  }
}

.is-zero .point {
  width: 8px;
  height: 8px;
  margin: -4px 0 0 -4px;
  background: var(--erp-color-border-strong);

  b {
    color: var(--erp-color-text-muted);
    font-size: 12px;
    font-weight: 400;
  }
}

.day {
  display: block;
  margin-top: 6px;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  text-align: center;
}

@keyframes reveal {
  from {
    clip-path: inset(-20% 100% -20% 0);
  }

  to {
    clip-path: inset(-20% 0 -20% 0);
  }
}

@media (prefers-reduced-motion: reduce) {
  svg {
    animation: none;
  }
}
</style>
