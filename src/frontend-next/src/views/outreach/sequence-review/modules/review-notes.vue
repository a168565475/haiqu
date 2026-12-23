<script setup lang="ts">
import { computed } from 'vue';
import StatusTag from '@/components/list/status-tag.vue';
import { issueText, valueLabels } from '../../sequenceDisplay';
import { missingValues } from '../letter-pieces';
import { injectSequenceReview } from '../use-sequence-review';

/** 审核前先看这里：版本、还空着的填空、AI 自己提出的问题 */
const { detail, generation, reviewing } = injectSequenceReview();

const missing = computed(() => (reviewing.value && generation.value ? missingValues(generation.value) : []));
</script>

<template>
  <section
    v-if="detail && generation"
    class="border-1 border-line rounded-8px border-solid bg-surface px-16px py-10px"
    aria-label="审核提示"
    data-testid="review-notes"
  >
    <p v-if="detail.stop_reason" class="mb-8px text-danger">{{ detail.stop_reason }}</p>
    <div class="flex flex-wrap items-center gap-x-16px gap-y-6px">
      <StatusTag :label="generation.variant === 'STANDARD' ? '标准版' : '询问版'" tone="active" />
      <StatusTag v-if="generation.needs_attention" label="需要特别留意" tone="waiting" />
      <span v-if="missing.length" class="flex flex-wrap items-center gap-x-12px gap-y-4px" data-testid="missing-values">
        <strong class="font-600">还没填</strong>
        <span v-for="item in missing" :key="item.name" class="text-warning">
          {{ valueLabels[item.name] }}
          <span v-if="item.effect" class="text-secondary">（{{ item.effect }}）</span>
        </span>
      </span>
      <span v-else-if="reviewing" class="text-success">填空都填好了</span>
    </div>
    <ul v-if="generation.issues.length || generation.warnings.length" class="notes-list">
      <li v-for="line in generation.issues" :key="`i${line}`" class="text-warning">{{ issueText(line) }}</li>
      <li v-for="line in generation.warnings" :key="`w${line}`" class="text-secondary">{{ line }}</li>
    </ul>
  </section>
</template>

<style scoped lang="scss">
// 问题多时自己滚动，不把信挤出屏幕
.notes-list {
  max-height: 88px;
  margin-top: 6px;
  padding-left: 16px;
  overflow: auto;
  list-style: disc;
}
</style>
