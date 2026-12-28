<script setup lang="ts">
import { computed } from 'vue';
import StatusTag from '@/components/list/status-tag.vue';
import { modelLabel, reasoningLabel } from '../model-display';
import { providerOf, sharedModelRow } from '../use-ai-models';
import type { Service } from '../use-ai-models';

/** 一件事一行：用哪家、型号、思考强度、现在正不正常 */
const props = defineProps<{ service: Service }>();
const { state, canEdit } = props.service.module;
const { page, form } = state;
const kind = props.service.key;

const providerField = ({ writing: 'write_provider', searching: 'search_provider', assistant: 'provider' } as const)[
  kind
];
const chosen = computed({
  get: () => (form[providerField] === 'deepseek' ? 'deepseek' : 'openai'),
  set: value => {
    form[providerField] = value;
  }
});
const onDeepseek = computed(() => chosen.value === 'deepseek');
const isFake = computed(() => providerOf(kind, form) === 'fake');

/** 不能选的直接写出来：上网搜用 DeepSeek 时型号是定死的；和写信共用 OpenAI 型号时在写信那行改 */
const fixed = computed(() => {
  if (isFake.value) return { model: '假模型', effort: '—' };
  if (kind === 'searching' && onDeepseek.value) return { model: 'DeepSeek Flash（只有它能搜）', effort: '低（固定）' };
  if (kind === 'searching' && sharedModelRow(form) === 'writing')
    return { model: '和写信的一样', effort: '和写信的一样' };
  return null;
});

const fields = computed(() => {
  if (!onDeepseek.value) return { model: 'openai_model', effort: 'reasoning_effort' } as const;
  return kind === 'assistant'
    ? ({ model: 'deepseek_model', effort: 'deepseek_effort' } as const)
    : ({ model: 'write_model', effort: 'write_effort' } as const);
});
const models = computed(() =>
  ((onDeepseek.value ? page.value?.deepseek_models : page.value?.models) ?? []).map(item => ({
    value: item.id,
    label: modelLabel(item, chosen.value)
  }))
);
const efforts = computed(() => {
  if (onDeepseek.value) return page.value?.deepseek_efforts ?? [];
  return [...(kind === 'assistant' ? [] : ['']), ...(page.value?.reasoning_choices ?? [])];
});

/** 试用时出过的问题，用的时候一直写着 */
const caution = computed(() => {
  if (kind === 'writing' && onDeepseek.value) {
    const slow = form.write_model.includes('pro') ? 'V4 Pro 更慢、更贵，试下来没有更准，回信可能要等两分钟。' : '';
    return `${slow}AI 写的回信、超级开发信和译文，试用时出过错，页面上会提醒业务员仔细看`;
  }
  if (kind === 'searching' && onDeepseek.value) return '上网搜用 DeepSeek 是新接的，结果请核对出处';
  return '';
});
</script>

<template>
  <section class="service" :aria-label="service.name">
    <div class="name">
      <strong class="block font-600">{{ service.name }}</strong>
      <span class="text-12px text-secondary">{{ service.covers }}</span>
    </div>
    <ElRadioGroup v-model="chosen" class="provider" :aria-label="`${service.name}用哪家`" :disabled="!canEdit">
      <ElRadioButton value="openai">OpenAI</ElRadioButton>
      <ElRadioButton value="deepseek">DeepSeek</ElRadioButton>
    </ElRadioGroup>
    <template v-if="fixed">
      <span class="model">{{ fixed.model }}</span>
      <span class="effort">{{ fixed.effort }}</span>
    </template>
    <template v-else>
      <ElSelect v-model="form[fields.model]" class="model" :aria-label="`${service.name}的型号`" :disabled="!canEdit">
        <ElOption v-for="item in models" :key="item.value" :value="item.value" :label="item.label" />
      </ElSelect>
      <ElSelect
        v-model="form[fields.effort]"
        class="effort"
        :aria-label="`${service.name}的思考强度`"
        :disabled="!canEdit"
        :empty-values="[null, undefined]"
      >
        <ElOption v-for="value in efforts" :key="value || 'default'" :value="value" :label="reasoningLabel(value)" />
      </ElSelect>
    </template>
    <div class="status"><StatusTag :tone="service.status.tone" :label="service.status.label" /></div>
    <p v-if="service.status.help" class="note" :class="`is-${service.status.tone}`" role="status">
      {{ service.status.help }}
    </p>
    <p v-if="caution" class="note text-secondary">{{ caution }}</p>
  </section>
</template>

<style scoped lang="scss">
.service {
  display: grid;
  align-items: center;
  padding: 12px 16px;
  border-top: 1px solid var(--erp-color-border);
  grid-template-columns: var(--service-columns);
  gap: 6px 16px;
}

.note {
  grid-column: 2 / -1;
  line-height: 20px;

  &.is-danger {
    color: var(--erp-color-danger);
  }

  &.is-waiting {
    color: var(--erp-color-warning);
  }
}

/* 窄屏折成两段：上面是哪件事和现在的状态，下面是三样选择 */
@container services (max-width: 940px) {
  .service {
    grid-template-columns: auto minmax(0, 1fr) 112px;
  }

  .name {
    grid-column: 1 / 3;
  }

  .status {
    grid-column: 3;
    grid-row: 1;
    justify-self: end;
  }

  .note {
    grid-column: 1 / -1;
  }
}
</style>
