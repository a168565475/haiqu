<script setup lang="ts">
import { formatDateTime } from '@/utils/format';
import type { PaymentStep } from '@/types/businessPurchasing';

/** 列表里的审批，一行写完：谁批过了、现在等谁、后面还有谁 */
defineProps<{ steps: PaymentStep[] }>();
const said = ({ state, who }: PaymentStep) => {
  const names = who.join('、') || '没设人';
  return { done: `${names} 同意`, rejected: `${names} 退回`, now: `等 ${names}`, later: names }[state];
};
</script>

<template>
  <ol v-if="steps.length">
    <li
      v-for="(step, index) in steps"
      :key="index"
      :class="`is-${step.state}`"
      :title="step.at ? formatDateTime(step.at) : undefined"
    >
      {{ said(step) }}
    </li>
  </ol>
  <template v-else>不用审批</template>
</template>

<style scoped lang="scss">
ol {
  display: flex;
  gap: 12px;
  white-space: nowrap;
}

.is-now {
  font-weight: 600;
}

.is-done {
  color: var(--erp-color-success);
}

.is-later {
  color: var(--erp-color-text-muted);
}

.is-rejected {
  color: var(--erp-color-danger);
}
</style>
