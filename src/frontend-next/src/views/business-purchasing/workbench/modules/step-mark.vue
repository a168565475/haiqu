<script setup lang="ts">
import type { WorkbenchStep } from '@/types/businessPurchasing';

/** 一步的记号：办完打勾，正该办的亮着，办了一部分的画到几成 */
defineProps<{ step: WorkbenchStep }>();
</script>

<template>
  <span class="step-mark" :class="[`is-${step.state}`, { 'is-late': step.late }]">
    <span v-if="step.state === 'none'" class="mark">—</span>
    <svg v-else class="mark" viewBox="0 0 20 20" aria-hidden="true">
      <circle :class="{ track: step.percent }" cx="10" cy="10" r="8" />
      <path v-if="step.state === 'done'" d="M6.2 10.3 8.9 13l5-5.6" />
      <circle
        v-else-if="step.percent"
        class="arc"
        cx="10"
        cy="10"
        r="8"
        pathLength="100"
        :stroke-dasharray="`${step.percent} 100`"
      />
      <circle v-if="step.state === 'now'" class="dot" cx="10" cy="10" r="3.5" />
    </svg>
    <small v-if="step.note">{{ step.note }}</small>
  </span>
</template>

<style scoped lang="scss">
.step-mark {
  --tone: var(--erp-color-border-strong);

  position: relative;
  display: grid;
  justify-items: center;
  gap: 2px;
}

.mark {
  width: 20px;
  height: 20px;
  color: var(--erp-color-text-muted);
  line-height: 20px;
  text-align: center;
}

circle {
  fill: var(--erp-color-surface);
  stroke: var(--tone);
  stroke-width: 1.5;
}

path {
  fill: none;
  stroke: var(--erp-color-surface);
  stroke-linecap: round;
  stroke-linejoin: round;
  stroke-width: 1.8;
}

.track {
  stroke: var(--erp-color-border-strong);
}

.arc {
  fill: none;
  stroke: var(--tone);
  stroke-width: 2.5;
  transform: rotate(-90deg);
  transform-origin: center;
}

.is-done {
  --tone: var(--erp-color-brand);

  circle {
    fill: var(--tone);
  }
}

.is-part {
  --tone: var(--erp-color-brand);
}

.is-now {
  --tone: var(--erp-color-brand);

  .dot {
    fill: var(--tone);
  }

  small {
    color: var(--erp-color-text-primary);
  }
}

.is-late {
  --tone: var(--erp-color-danger);

  small {
    color: var(--erp-color-danger);
  }
}

small {
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 16px;
  white-space: nowrap;
}
</style>
