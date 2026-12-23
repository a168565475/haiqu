<script setup lang="ts">
import { computed } from 'vue';
import type { BoardProcess } from '../types';

/** 工序进度：圆环是完成比例。wide 用在整屏看板，下面多写一行计划完成日期 */
const props = defineProps<{ processes: BoardProcess[]; wide?: boolean }>();

const stateText = { done: '已完成', working: '进行中', waiting: '未开始', unknown: '进度未知' };

const steps = computed(() => {
  const current = props.processes.findIndex(process => process.state !== 'done');
  return props.processes.map((process, index) => ({
    ...process,
    inside: process.percent === null ? '—' : `${Math.floor(process.percent)}%`,
    // 第一道没做完的工序是当前瓶颈，只让通向它的连线流动
    classes: [`is-${process.state}`, { 'is-current': index === current, 'is-overdue': process.overdue }],
    description: [
      `${process.label}：${stateText[process.state]}`,
      process.percent === null ? process.reason : `${process.percent}%`,
      process.state === 'done' ? '' : process.note
    ]
      .filter(Boolean)
      .join('，')
  }));
});
</script>

<template>
  <ol class="process-track" :class="{ 'is-wide': wide }">
    <li
      v-for="step in steps"
      :key="step.label"
      :class="step.classes"
      :aria-label="step.description"
      :title="step.description"
    >
      <span class="step-ring">
        <svg viewBox="0 0 40 40" aria-hidden="true">
          <circle cx="20" cy="20" r="18" />
          <circle
            v-if="step.percent"
            class="ring-value"
            cx="20"
            cy="20"
            r="18"
            pathLength="100"
            :stroke-dasharray="`${step.percent} 100`"
          />
        </svg>
        {{ step.inside }}
      </span>
      <span class="label">
        {{ step.label }}
        <small v-if="wide">{{ step.note || '\u00a0' }}</small>
      </span>
    </li>
  </ol>
</template>

<style scoped lang="scss">
.process-track {
  --ring-size: 38px;

  container-type: inline-size;
  display: flex;
  padding: 0;
  margin: 0;
  list-style: none;
}

li {
  --step-color: rgb(82 112 150);

  position: relative;
  display: grid;
  flex: 1;
  gap: 5px;
  justify-items: center;
  min-width: 0;

  &::before {
    position: absolute;
    left: calc(-50% + var(--ring-size) / 2 + 3px);
    right: calc(50% + var(--ring-size) / 2 + 3px);
    top: calc(var(--ring-size) / 2 - 1px);
    height: 2px;
    content: '';
    background: var(--step-color);
    opacity: 0.55;
  }

  &:first-child::before,
  &:first-child::after {
    display: none;
  }

  &.is-done {
    --step-color: var(--board-cyan);
  }

  &.is-working {
    --step-color: var(--board-amber);
  }

  &.is-current::after {
    position: absolute;
    left: calc(-50% + var(--ring-size) / 2 + 3px);
    top: calc(var(--ring-size) / 2 - 3px);
    width: 6px;
    height: 6px;
    content: '';
    background: #ffe3bd;
    border-radius: 50%;
    animation: step-flow 1.9s ease-in-out infinite;
  }
}

.step-ring {
  isolation: isolate;
  position: relative;
  display: grid;
  place-items: center;
  width: var(--ring-size);
  height: var(--ring-size);
  color: var(--step-color);
  font-size: 12px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}

svg {
  position: absolute;
  inset: 0;
  z-index: -1;
  transform: rotate(-90deg);
}

circle {
  fill: rgb(13 30 52 / 70%);
  stroke: rgb(82 112 150 / 45%);
  stroke-width: 2.5;
}

.ring-value {
  fill: none;
  stroke: var(--step-color);
  stroke-linecap: round;
}

.is-done circle:first-child {
  fill: rgb(117 230 255 / 13%);
}

.label {
  color: var(--board-soft);
  font-size: 13px;
  line-height: 1.1;
  text-align: center;
  white-space: nowrap;
}

small {
  display: block;
  margin-top: 4px;
  color: var(--board-muted);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

.is-overdue small {
  color: var(--board-coral);
}

.is-wide {
  --ring-size: 50px;

  .step-ring {
    font-size: 14px;
  }

  .label {
    font-size: 15px;
  }

  .is-current::after {
    animation-name: step-flow-wide;
  }
}

/* 格子太窄时圆环几乎挨着，光点会压住数字 */
@container (width < 300px) {
  li.is-current::after {
    display: none;
  }
}

@keyframes step-flow {
  0% {
    opacity: 0;
  }

  40% {
    opacity: 1;
  }

  100% {
    opacity: 0;
    transform: translateX(14px);
  }
}

@keyframes step-flow-wide {
  0% {
    opacity: 0;
  }

  40% {
    opacity: 1;
  }

  100% {
    opacity: 0;
    transform: translateX(72px);
  }
}
</style>
