<script setup lang="ts">
import { computed } from 'vue';
import type { BizOptions, TemplateContent } from '@/types/businessPurchasing';

/** 每种付款方式在合同上怎么写 */
const props = defineProps<{ terms: BizOptions['payment_terms'] }>();
const content = defineModel<TemplateContent>({ required: true });
const KINDS = [
  { key: 'taxed', label: '含税' },
  { key: 'untaxed', label: '不含税' }
] as const;
const rows = computed(() => [
  ...props.terms
    .filter(term => term.value !== 'OTHER')
    .map(term => ({ key: term.value, label: term.label, sentence: content.value.payment_sentences[term.value] })),
  { key: 'ON_DELIVERY', label: '定金是别的数，尾款现结', sentence: content.value.overridden_sentences.ON_DELIVERY },
  { key: 'MONTHLY', label: '定金是别的数，尾款月结', sentence: content.value.overridden_sentences.MONTHLY }
]);
</script>

<template>
  <table class="sentences">
    <thead>
      <tr>
        <th>付款方式</th>
        <th v-for="kind in KINDS" :key="kind.key">{{ kind.label }}合同上写</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in rows" :key="row.key">
        <th>{{ row.label }}</th>
        <td v-for="kind in KINDS" :key="kind.key">
          <ElInput
            v-model="row.sentence[kind.key]"
            type="textarea"
            autosize
            :aria-label="`${row.label} ${kind.label}`"
          />
        </td>
      </tr>
    </tbody>
  </table>
</template>

<style scoped lang="scss">
.sentences {
  width: 100%;
  border-collapse: collapse;

  th,
  td {
    padding: 8px 12px;
    border-bottom: 1px solid var(--erp-color-border);
    text-align: left;
  }

  th {
    font-weight: 500;
    white-space: nowrap;
  }

  td {
    width: 41%;
  }
}
</style>
