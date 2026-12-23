<script setup lang="ts">
import type { CompanyScore } from '@/types/outreach';
import { dimPoints, dimWidth } from '../lead-display';

defineProps<{ score: CompanyScore }>();
</script>

<template>
  <section>
    <header class="mb-8px flex items-baseline gap-8px">
      <h3 class="text-15px font-600">评分</h3>
      <span>
        <strong class="text-18px font-600">{{ score.total }}</strong>
        / {{ score.assessed_max }}
      </span>
      <span v-if="score.band" class="text-secondary">{{ score.band }}</span>
    </header>
    <ul class="flex-col gap-8px">
      <li v-for="dim in score.dims" :key="dim.key" class="score-dim" :class="{ 'text-secondary': dim.points === null }">
        <span>{{ dim.label }}</span>
        <span class="score-bar"><i :style="{ width: dimWidth(dim) }" /></span>
        <span class="text-right">
          <strong class="font-600">{{ dimPoints(dim) }}</strong>
          <span class="text-12px text-secondary">/{{ dim.weight }}</span>
        </span>
        <span class="text-secondary">
          {{ dim.reason }}
          <span v-for="item in dim.evidence_ids" :key="item" class="ml-4px text-12px">{{ item }}</span>
        </span>
      </li>
    </ul>
  </section>
</template>

<style scoped lang="scss">
.score-dim {
  display: grid;
  align-items: center;
  gap: 12px;
  grid-template-columns: 112px 120px 84px minmax(0, 1fr);
}

.score-bar {
  height: 6px;
  overflow: hidden;
  border-radius: 3px;
  background: var(--erp-status-neutral-background);

  i {
    display: block;
    height: 100%;
    background: var(--erp-color-brand);
  }
}
</style>
