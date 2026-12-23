<script setup lang="ts">
/** 到货进度；后端没有给出可信百分比时写「待核对」 */
defineProps<{ percent: number | null }>();
</script>

<template>
  <div v-if="percent !== null" class="flex-y-center gap-8px" data-testid="receipt-progress">
    <ElProgress
      class="w-76px"
      :percentage="percent"
      :show-text="false"
      :stroke-width="8"
      :status="percent === 100 ? 'success' : undefined"
      :aria-label="`到货进度 ${percent}%`"
    />
    <span class="tabular-nums">{{ percent }}%</span>
  </div>
  <span v-else class="text-secondary" data-testid="receipt-progress-unknown">待核对</span>
</template>
