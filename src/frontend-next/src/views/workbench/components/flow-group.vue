<script setup lang="ts" generic="Key extends string">
import type { Component } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import FlowCard from './flow-card.vue';
import type { FlowTone } from './flow-card.vue';

export interface FlowStep<K extends string = string> {
  key: K;
  title: string;
  /** null 表示没有权限，不能显示成 0 */
  count: number | null | undefined;
  unit: string;
  icon: Component;
  /** 有数量时的颜色；没有数量一律变灰 */
  tone: FlowTone;
  wait?: string;
  note?: string;
}

/** 一组待办卡片；chain 表示前后相接的步骤，画出流向 */
defineProps<{ title: string; steps: Array<FlowStep<Key>>; chain?: boolean }>();
const emit = defineEmits<{ select: [key: Key] }>();

function toneOf({ count, tone, wait }: FlowStep<Key>): FlowTone {
  if (count === null || count === undefined) return 'hidden';
  if (!count) return 'idle';
  return wait ? 'late' : tone;
}
function noteOf({ count, note }: FlowStep<Key>) {
  if (count === null || count === undefined) return '无查看权限';
  return count ? note : '没有要办的';
}
</script>

<template>
  <PagePanel :title="title">
    <div class="cards" :class="{ 'is-chain': chain }" :style="{ '--columns': steps.length }">
      <FlowCard
        v-for="(step, index) in steps"
        :key="step.key"
        :icon="step.icon"
        :title="step.title"
        :count="step.count"
        :unit="step.unit"
        :tone="toneOf(step)"
        :wait="step.count ? step.wait : ''"
        :note="noteOf(step)"
        :pipe="chain && index < steps.length - 1 ? 'right' : undefined"
        :data-key="step.key"
        @click="emit('select', step.key)"
      />
    </div>
  </PagePanel>
</template>

<style scoped>
.cards {
  --pipe: 12px;

  display: grid;
  gap: var(--pipe);
  grid-template-columns: repeat(var(--columns), minmax(0, 1fr));
}

.cards.is-chain {
  --pipe: 28px;
}

@container workbench (max-width: 760px) {
  .cards {
    gap: 12px;
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
