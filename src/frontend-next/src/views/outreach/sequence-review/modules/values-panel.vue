<script setup lang="ts">
import PagePanel from '@/components/page/page-panel.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { SequenceValueName } from '@/types/outreach';
import { valueLabels, valueLimits } from '../../sequenceDisplay';
import { paragraphNames, valueNames } from '../letter-pieces';
import { injectSequenceReview } from '../use-sequence-review';

/** AI 填的内容：每一项后面标出用了哪条资料，可以改了再重新套进信里 */
const { detail, generation, form, variant, reviewing, busy, dirty, saveValues, reset } = injectSequenceReview();

const refs = (name: string) => generation.value?.evidence_refs?.[name] ?? [];
const isEdited = (name: string) => generation.value?.edited_by_reviewer?.includes(name) ?? false;

function evidenceText(ref: string) {
  const item = detail.value?.evidence.find(evidence => evidence.ref === ref);
  return item?.text.slice(0, 240) || '证据已不存在';
}

/** 中文说明对应保存过的内容，改了还没保存时不显示 */
function chinese(name: SequenceValueName) {
  const current = generation.value;
  return form[name] === current?.values?.[name] ? current?.values_zh?.[name] : '';
}

function placeholder(name: SequenceValueName) {
  if (paragraphNames.includes(name)) return '可以不写；不写就整段去掉';
  return name === 'brand' ? '不写就用公司名' : '';
}
</script>

<template>
  <PagePanel v-if="generation" title="AI 填的内容">
    <template v-if="reviewing" #actions>
      <ElButton v-if="dirty" :disabled="!!busy" @click="reset">撤销修改</ElButton>
      <ElButton type="primary" plain :disabled="!dirty || !!busy" :loading="busy === 'save'" @click="saveValues">
        保存修改
      </ElButton>
    </template>
    <ElForm label-position="top" class="values-form" :disabled="!reviewing || !!busy" @submit.prevent>
      <ElFormItem v-for="name in valueNames" :key="name">
        <template #label>
          <span class="inline-flex flex-wrap items-center gap-4px">
            {{ valueLabels[name] }}
            <StatusTag v-if="isEdited(name)" label="人工改过" tone="neutral" />
            <ElTooltip v-for="ref in refs(name)" :key="ref" placement="top" :show-after="200">
              <template #content>
                <div class="max-w-360px">{{ evidenceText(ref) }}</div>
              </template>
              <span class="cursor-help"><StatusTag :label="ref" tone="active" /></span>
            </ElTooltip>
          </span>
        </template>
        <ElInput
          v-model="form[name]"
          :aria-label="valueLabels[name]"
          :maxlength="valueLimits[name]"
          show-word-limit
          :type="paragraphNames.includes(name) ? 'textarea' : 'text'"
          :autosize="{ minRows: 2, maxRows: 8 }"
          :placeholder="placeholder(name)"
        />
        <p v-if="chinese(name)" class="mt-4px text-12px text-secondary leading-18px">{{ chinese(name) }}</p>
      </ElFormItem>
      <ElFormItem label="用哪个版本">
        <ElRadioGroup v-model="variant" aria-label="用哪个版本">
          <ElRadio value="STANDARD">标准版</ElRadio>
          <ElRadio value="EXPLORATORY">询问版（不提对方品类和需求）</ElRadio>
        </ElRadioGroup>
      </ElFormItem>
    </ElForm>
    <p v-if="generation.notes_zh">
      <strong class="font-600">AI 说明：</strong>
      {{ generation.notes_zh }}
    </p>
  </PagePanel>
</template>

<style scoped lang="scss">
.values-form :deep(.el-form-item) {
  margin-bottom: 12px;
}
</style>
