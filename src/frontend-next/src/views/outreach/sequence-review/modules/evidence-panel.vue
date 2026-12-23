<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import FactList from '@/components/page/fact-list.vue';
import PagePanel from '@/components/page/page-panel.vue';
import { injectSequenceReview } from '../use-sequence-review';

/** AI 写信的依据：研究摘要，以及每一条原始资料 */
const { detail } = injectSequenceReview();

const research = computed(() => detail.value?.research);
const withRefs = (text: string, refs: string[]) => `${text}（${refs.join('、')}）`;

const researchFacts = computed(() => {
  const { products = [], buyer_needs: needs = [] } = research.value ?? {};
  return [
    { label: '在卖', value: products.map(item => withRefs(item.name, item.evidence_ids)).join('；') },
    { label: '需求', value: needs.map(item => withRefs(item.need, item.evidence_ids)).join('；') }
  ].filter(item => item.value);
});

const summaryText = (text: string) => (text.length > 60 ? `${text.slice(0, 60)}…` : text);
/** 网址来自外部资料，不是网页地址的只显示文字 */
const isWebUrl = (url: string) => /^https?:\/\//i.test(url);
</script>

<template>
  <PagePanel v-if="research" title="研究摘要" :note="`${formatDateTime(research.created_at)} · ${research.model_name}`">
    <p class="mb-8px">{{ research.summary_zh || '—' }}</p>
    <FactList v-if="researchFacts.length" :facts="researchFacts" :label-width="32" />
  </PagePanel>
  <PagePanel v-if="detail" title="资料（证据）" :note="`${detail.evidence.length} 条`">
    <p v-if="!detail.evidence.length" class="text-secondary">这家公司没有任何资料</p>
    <details v-for="item in detail.evidence" :key="item.ref" class="evidence">
      <summary>
        <strong class="font-600">{{ item.ref }}</strong>
        {{ item.source }}
        <span class="text-12px text-secondary">{{ summaryText(item.text) }}</span>
      </summary>
      <a v-if="isWebUrl(item.url)" :href="item.url" target="_blank" rel="noopener noreferrer">{{ item.url }}</a>
      <span v-else-if="item.url" class="text-12px text-secondary">{{ item.url }}</span>
      <p>{{ item.text }}</p>
    </details>
  </PagePanel>
</template>

<style scoped lang="scss">
.evidence {
  padding: 6px 0;
  border-top: 1px solid var(--erp-color-border);

  &:first-of-type {
    border-top: 0;
  }

  summary {
    cursor: pointer;
  }

  a {
    color: var(--erp-color-selected-text);
    font-size: 12px;
    word-break: break-all;
  }

  p {
    margin-top: 6px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
}
</style>
