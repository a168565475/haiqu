<script setup lang="ts">
import { computed } from 'vue';

/** 一个阶段的完成比例；没有有效百分比时原样显示原因，不画成 0% */
const props = defineProps<{ label: string; percentage: number | null; status: string; display?: string }>();
const percent = computed(() => {
  const known = props.status === 'READY' && props.percentage !== null && Number.isFinite(props.percentage);
  return known ? Math.max(0, Math.min(100, Number(props.percentage))) : null;
});
</script>

<template>
  <span v-if="percent === null" class="text-12px text-secondary">{{ display || '—' }}</span>
  <template v-else>
    <span>{{ display || `${percent}%` }}</span>
    <span
      class="track"
      role="progressbar"
      :aria-label="label"
      :aria-valuenow="percent"
      :aria-valuemin="0"
      :aria-valuemax="100"
    >
      <i class="fill" :style="{ width: `${percent}%` }"></i>
    </span>
  </template>
</template>

<style scoped>
.track {
  display: block;
  height: 5px;
  overflow: hidden;
  border-radius: 3px;
  background: var(--erp-color-neutral-hover);
}

.fill {
  display: block;
  height: 100%;
  background: var(--erp-color-brand);
}
</style>
