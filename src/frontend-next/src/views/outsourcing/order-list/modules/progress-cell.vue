<script setup lang="ts">
import { computed } from 'vue';
import { unifiedPlanProgress } from '@/utils/unifiedOutsourcingDisplay';
import type { UnifiedOutsourcingOrder } from '@/types/unifiedOutsourcing';

/** 外发或入库进度；没有核算依据时显示横线，不能当成 0% */
const props = defineProps<{
  row: UnifiedOutsourcingOrder;
  field: 'dispatch_progress' | 'receipt_progress';
  label: string;
}>();
const progress = computed(() => unifiedPlanProgress(props.row, props.field));
</script>

<template>
  <span v-if="field === 'dispatch_progress' && row.dispatch_required === false">无需外发</span>
  <ElProgress
    v-else-if="progress !== null"
    :aria-label="label"
    :percentage="progress"
    :stroke-width="6"
    :status="progress >= 100 ? 'success' : undefined"
  >
    <span class="progress-value text-12px">{{ progress }}%</span>
  </ElProgress>
  <span v-else>—</span>
</template>

<style scoped>
.el-progress :deep(.el-progress__text) {
  min-width: 40px;
  margin-left: 4px;
}
</style>
