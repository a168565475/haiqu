<script setup lang="ts">
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import { injectSequenceReview } from '../use-sequence-review';

/** AI 检查结果；点一条问题跳到那一封 */
const { detail, step } = injectSequenceReview();
</script>

<template>
  <section v-if="detail?.ai_check" class="ai-check" :class="{ 'is-clean': !detail.ai_check.problems.length }">
    <p class="flex flex-wrap items-baseline gap-8px">
      <strong class="font-600">AI 检查</strong>
      <span>{{ detail.ai_check.summary_zh || (detail.ai_check.problems.length ? '' : '没发现问题') }}</span>
      <span class="text-12px text-secondary">{{ formatDateTime(detail.ai_check.checked_at) }}</span>
    </p>
    <ul v-if="detail.ai_check.problems.length" class="problems">
      <li v-for="(item, index) in detail.ai_check.problems" :key="index">
        <button type="button" @click="step = item.step">
          <StatusTag
            :label="`第 ${item.step} 封 · ${item.kind_label}`"
            :tone="item.severity === 'error' ? 'danger' : 'waiting'"
          />
          <span>{{ item.problem_zh }}</span>
          <q v-if="item.quote" class="text-secondary">{{ item.quote }}</q>
        </button>
      </li>
    </ul>
  </section>
</template>

<style scoped lang="scss">
.ai-check {
  padding: 10px 12px;
  border: 1px solid var(--erp-color-warning-border);
  border-radius: var(--erp-radius-control);
  background: var(--erp-color-warning-soft);

  &.is-clean {
    border-color: var(--erp-color-success-border);
    background: var(--erp-color-success-soft);
  }
}

.problems {
  max-height: 140px;
  margin-top: 4px;
  overflow: auto;

  button {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 8px;
    padding: 3px 0;
    border: 0;
    color: inherit;
    background: none;
    font: inherit;
    text-align: left;
    cursor: pointer;

    &:hover {
      text-decoration: underline;
    }
  }
}
</style>
