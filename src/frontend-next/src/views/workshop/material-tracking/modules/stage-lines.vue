<script setup lang="ts">
import { computed } from 'vue';
import type { MaterialTrackingRow } from '@/types/materialTracking';
import { cellText, cellTitle, columns, hasDetail } from '../tracking-stages';
import type { StageLine, TableStage } from '../tracking-stages';

/** 一列里的几个环节：短名称在左，日期在右；有批次的日期可以点开 */
const props = defineProps<{ row: MaterialTrackingRow; lines: StageLine[] }>();
const emit = defineEmits<{ open: [stage: TableStage] }>();

const items = computed(() =>
  props.lines.map(({ stage, label }) => ({
    stage,
    label,
    text: cellText(props.row, stage),
    title: cellTitle(props.row, stage),
    clickable: hasDetail(props.row, stage)
  }))
);
</script>

<template>
  <div class="text-12px leading-20px">
    <div v-for="item in items" :key="item.stage" class="flex gap-6px">
      <span class="shrink-0 text-secondary">{{ item.label }}</span>
      <button
        v-if="item.clickable"
        type="button"
        class="tracking-cell-link min-w-0 ellipsis-text text-left"
        :aria-label="`${columns[item.stage]} ${item.text}`"
        :title="item.title"
        @click="emit('open', item.stage)"
      >
        {{ item.text }}
      </button>
      <span v-else class="min-w-0 ellipsis-text" :title="item.title">{{ item.text }}</span>
    </div>
  </div>
</template>

<style scoped>
.tracking-cell-link {
  padding: 0;
  color: var(--erp-color-selected-text);
  background: transparent;
}

.tracking-cell-link:hover {
  text-decoration: underline;
}
</style>
