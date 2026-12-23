<script setup lang="ts">
import { computed } from 'vue';

/** 总进度；有工序取不到进度时显示“—”，不能显示成 0 */
const props = defineProps<{ percentage: number | null; failed: boolean }>();

const hint = computed(() => {
  if (props.failed) return '进度加载失败，请刷新重试';
  return props.percentage === null ? '部分工序进度暂不可用' : '四个环节各占25%';
});
</script>

<template>
  <div class="flex-col gap-4px tabular-nums" :title="hint" data-overall>
    <span>{{ percentage === null ? '—' : `${percentage}%` }}</span>
    <ElProgress v-if="percentage !== null" :percentage="percentage" :stroke-width="6" :show-text="false" />
  </div>
</template>
