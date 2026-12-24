<script setup lang="ts">
import CountUp from '@/components/page/count-up.vue';
import type { BoardMetric } from '../types';

defineProps<{ items: BoardMetric[] }>();
/** 不良、逾期为 0 时是好事，不标红 */
const tone = (item: BoardMetric) =>
  item.tone === 'bad' && Number.parseFloat(String(item.value)) === 0 ? '' : item.tone;
</script>

<template>
  <section class="board-metrics" aria-label="关键指标">
    <article v-for="item in items" :key="item.label" :class="tone(item) && `is-${tone(item)}`">
      <span class="metric-label">{{ item.label }}</span>
      <CountUp v-if="item.value !== null" class="metric-value" :value="item.value" />
      <span v-else class="metric-value is-blank" title="没有数据或无权查看">—</span>
      <span v-if="item.comparison" class="metric-comparison" :class="{ 'is-good': item.comparison.good }">
        较昨日
        <b>{{ item.comparison.direction === 'up' ? '↑' : '↓' }} {{ item.comparison.text }}</b>
      </span>
    </article>
  </section>
</template>

<style scoped lang="scss">
.board-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  grid-template-rows: repeat(3, minmax(0, 1fr));
  gap: 12px;
  min-height: 0;
}

article {
  --metric-color: var(--board-text);

  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: 13px 18px 10px;
  overflow: hidden;
  background: linear-gradient(130deg, rgb(24 45 76 / 78%), rgb(11 20 38 / 82%));
  border: 1px solid rgb(56 84 125 / 60%);
  border-radius: 13px;
  box-shadow: inset 0 1px rgb(138 200 255 / 6%);

  &.is-accent {
    --metric-color: #8decff;

    background: linear-gradient(125deg, rgb(25 80 118 / 66%), rgb(15 30 55 / 84%));
    border-color: rgb(66 157 203 / 58%);
  }

  &.is-warn {
    --metric-color: var(--board-amber);
  }

  &.is-bad {
    --metric-color: var(--board-coral);
  }

  /* 只有重点卡片的上沿有流光，满屏都动反而看不出重点 */
  &.is-accent::before {
    position: absolute;
    inset: 0 auto auto 0;
    width: 34%;
    height: 1px;
    content: '';
    background: linear-gradient(90deg, transparent, #a6efff, transparent);
    animation: edge-travel 8s linear infinite;
  }

  &:nth-child(2n)::before {
    animation-delay: -3s;
  }

  &:nth-child(3n)::before {
    animation-delay: -5.5s;
  }
}

.metric-label {
  color: var(--board-soft);
  font-size: 15px;
  line-height: 1.2;
}

.metric-value {
  color: var(--metric-color);
  font-family: 'Helvetica Neue', Arial, sans-serif;
  font-size: 42px;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  line-height: 1;
  letter-spacing: -0.5px;

  &.is-blank {
    color: var(--board-muted);
  }
}

.metric-comparison {
  position: absolute;
  right: 16px;
  bottom: 13px;
  display: grid;
  gap: 3px;
  justify-items: end;
  color: var(--board-muted);
  font-size: 13px;
  line-height: 1.2;

  b {
    color: var(--board-coral);
    font-size: 15px;
    font-weight: 500;
  }

  &.is-good b {
    color: var(--board-cyan);
  }
}

@keyframes edge-travel {
  from {
    transform: translateX(-110%);
  }

  to {
    transform: translateX(420%);
  }
}
</style>
