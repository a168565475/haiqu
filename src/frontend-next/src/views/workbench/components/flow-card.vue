<script setup lang="ts">
import type { Component } from 'vue';
import CountUp from '@/components/page/count-up.vue';

/**
 * 工作台上的一处待办：图标、有几件、最急的等了多久。颜色只表示急不急。
 * 几处连成一条流程时用 pipe 画出去向，外层用 --pipe 给出间距。
 */
export type FlowTone = 'late' | 'today' | 'normal' | 'idle' | 'hidden';

defineProps<{
  icon: Component;
  title: string;
  count: number | null | undefined;
  unit: string;
  tone: FlowTone;
  /** 最急的情况，例如“晚 3 天” */
  wait?: string;
  note?: string;
  /** right：流向右边的下一处；left：从左边流进来 */
  pipe?: 'right' | 'left';
  disabled?: boolean;
}>();
</script>

<template>
  <button type="button" class="flow-card" :class="`is-${tone}`" :disabled="disabled || count == null">
    <span class="body">
      <span class="layout">
        <span class="icon"><component :is="icon" aria-hidden="true" /></span>
        <span class="text">
          <span class="queue-title block font-500">{{ title }}</span>
          <span v-if="wait" class="wait block font-500">{{ wait }}</span>
          <span v-if="note" class="block text-12px text-secondary">{{ note }}</span>
        </span>
        <span class="figure">
          <CountUp v-if="count != null" :value="count" />
          <template v-else>—</template>
          <small>{{ unit }}</small>
        </span>
      </span>
    </span>
    <span v-if="pipe" class="pipe" :class="`to-${pipe}`" aria-hidden="true"><i></i></span>
  </button>
</template>

<style scoped lang="scss">
.flow-card {
  --tone: var(--erp-color-brand);
  --line: var(--erp-color-brand-light-5);

  position: relative;
  display: grid;
  min-width: 0;
  min-height: 84px;
  align-items: center;
  padding: 10px 14px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  color: inherit;
  background: var(--erp-color-surface);
  text-align: left;
  cursor: pointer;

  &:hover:not(:disabled) {
    border-color: var(--tone);
  }

  &:disabled {
    cursor: default;
  }
}

.body {
  display: block;
  min-width: 0;
  container: flow-card / inline-size;
}

.layout {
  display: grid;
  align-items: center;
  gap: 4px 12px;
  grid-template-areas: 'icon text figure';
  grid-template-columns: 40px minmax(0, 1fr) auto;
}

.text {
  min-width: 0;
  grid-area: text;
}

// 放不下一行时，图标和数字在上，文字在下
@container flow-card (max-width: 230px) {
  .layout {
    grid-template-areas:
      'icon figure'
      'text text';
    grid-template-columns: 40px minmax(0, 1fr);
  }
}

.icon {
  display: grid;
  grid-area: icon;
  width: 40px;
  height: 40px;
  place-items: center;
  border-radius: 8px;
  color: var(--tone);
  background: var(--erp-color-selected);

  svg {
    width: 22px;
    height: 22px;
  }
}

.wait {
  color: var(--tone);
}

.figure {
  grid-area: figure;
  color: var(--tone);
  font-size: 32px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  line-height: 40px;

  > small {
    margin-left: 2px;
    color: var(--erp-color-text-secondary);
    font-size: 12px;
    font-weight: 400;
  }
}

.is-late {
  --tone: var(--erp-color-danger);
  --line: var(--erp-color-danger);

  border-color: var(--erp-color-danger-border);
  background: var(--erp-color-danger-soft);

  .icon {
    background: var(--erp-color-surface);
  }
}

.is-today {
  --tone: var(--erp-color-warning);
  --line: var(--erp-color-warning);

  border-color: var(--erp-color-warning-border);
  background: var(--erp-color-warning-soft);

  .icon {
    background: var(--erp-color-surface);
  }
}

.is-idle,
.is-hidden {
  --tone: var(--erp-color-text-secondary);
  --line: var(--erp-color-border);

  .icon {
    background: var(--erp-color-neutral-hover);
  }

  .icon svg,
  .figure {
    opacity: 0.5;
  }
}

// 连到仓库的管线：箭头是货走的方向，有单要办时有一个点沿线移动
.pipe {
  position: absolute;
  top: calc(50% - 1px);
  left: calc(100% + 1px);
  width: calc(var(--pipe) - 8px);
  height: 2px;
  background: var(--line);
  pointer-events: none;

  &::after {
    position: absolute;
    top: -4px;
    left: 100%;
    border: 5px solid transparent;
    border-right-width: 0;
    border-left-color: var(--line);
    content: '';
  }

  i {
    position: absolute;
    top: -3px;
    left: -4px;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--tone);
    animation: flow 2.4s ease-in-out infinite;
  }
}

.pipe.to-left {
  right: calc(100% + 1px);
  left: auto;
  transform: translateX(-6px);
}

.is-idle .pipe i,
.is-hidden .pipe i {
  display: none;
}

@keyframes flow {
  0% {
    opacity: 0;
    transform: translateX(0);
  }

  20%,
  80% {
    opacity: 1;
  }

  100% {
    opacity: 0;
    transform: translateX(calc(var(--pipe) - 12px));
  }
}

@media (prefers-reduced-motion: reduce) {
  .pipe i {
    display: none;
  }
}

@container workbench (max-width: 760px) {
  .pipe {
    display: none;
  }
}
</style>
