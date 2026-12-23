<script setup lang="ts">
import PagePanel from '@/components/page/page-panel.vue';
import type { LetterVariantCode, TemplateIssue } from '@/types/outreach';
import { issueWhere } from '../template-letters';
import { injectTemplateEditor } from '../use-template-editor';

/** 整套模板的检查结果；点一条跳到那一封 */
const { errors, warnings, select } = injectTemplateEditor();

function jump(issue: TemplateIssue) {
  select({
    step: issue.step_number ?? 1,
    language: issue.language_code,
    variant: issue.variant as LetterVariantCode
  });
}
</script>

<template>
  <PagePanel title="检查结果" :note="errors.length ? `${errors.length} 个问题没解决，不能审定` : ''">
    <p v-if="!errors.length && !warnings.length" class="text-success">没有问题，可以审定</p>
    <ul v-else class="flex-col gap-8px">
      <li
        v-for="(issue, index) in [...errors, ...warnings]"
        :key="index"
        :class="issue.level === 'error' ? 'text-danger' : 'text-warning'"
      >
        <button v-if="issue.step_number" type="button" class="where" @click="jump(issue)">
          {{ issueWhere(issue) }}
        </button>
        <strong v-else class="block font-600">{{ issueWhere(issue) }}</strong>
        {{ issue.message }}
      </li>
    </ul>
  </PagePanel>
</template>

<style scoped lang="scss">
.where {
  display: block;
  padding: 0;
  border: 0;
  color: inherit;
  background: none;
  font: inherit;
  font-weight: 600;
  text-align: left;
  text-decoration: underline;
  text-underline-offset: 2px;
  cursor: pointer;
}
</style>
