<script setup lang="ts">
import { computed, ref } from 'vue';
import StatusTag from '@/components/list/status-tag.vue';
import { letterPieces, splitAtPoster } from '../letter-pieces';
import { injectSequenceReview } from '../use-sequence-review';
import AiCheck from './ai-check.vue';
import LetterToolbar from './letter-toolbar.vue';
import PosterImage from './poster-image.vue';

/** 信的原文和中文对照；英文里标出重点句和填进去的内容 */
const { detail, generation, draft, isSuper, editing, letterForm } = injectSequenceReview();

const showChinese = ref(true);
const viewLocal = ref(true);

const hasLocal = computed(() => Boolean(detail.value?.local_language && draft.value?.body_local));
const showingLocal = computed(() => hasLocal.value && viewLocal.value);
const pieces = computed(() =>
  draft.value
    ? letterPieces(draft.value.body, draft.value.emphasis ?? [], Object.values(generation.value?.values ?? {}))
    : []
);
const localParts = computed(() => splitAtPoster(draft.value?.body_local ?? ''));
const englishParts = computed(() => splitAtPoster(draft.value?.body ?? ''));
const hasFilled = computed(() => pieces.value.some(piece => piece.filled));
/** 没有当地语言的译文时，发出去的就是英文 */
const sendsEnglish = computed(
  () => !detail.value?.local_language || detail.value.send_english || !draft.value?.body_local
);
</script>

<template>
  <section
    v-if="detail"
    class="min-h-0 min-w-0 flex-col gap-12px border-1 border-line rounded-8px border-solid bg-surface p-16px"
    aria-label="开发信"
  >
    <LetterToolbar class="shrink-0" />
    <div class="letter-scroll">
      <AiCheck />
      <ElForm v-if="draft && editing" label-position="top" data-testid="letter-form" @submit.prevent>
        <ElFormItem label="标题">
          <ElInput v-model="letterForm.subject" maxlength="250" show-word-limit />
        </ElFormItem>
        <ElFormItem label="正文">
          <ElInput
            v-model="letterForm.body"
            type="textarea"
            :autosize="{ minRows: 14, maxRows: 30 }"
            maxlength="6000"
            show-word-limit
          />
        </ElFormItem>
      </ElForm>
      <template v-else-if="draft">
        <div class="flex flex-wrap items-center gap-12px">
          <ElRadioGroup v-if="hasLocal" v-model="viewLocal" size="small" aria-label="看哪种语言">
            <ElRadioButton :value="true">{{ detail.local_language_label }}</ElRadioButton>
            <ElRadioButton :value="false">英文</ElRadioButton>
          </ElRadioGroup>
          <span v-if="!showingLocal && draft.emphasis?.length" class="text-12px text-secondary">
            <mark class="is-emphasis">黄色</mark>
            是模板标的重点句
          </span>
          <span v-if="!showingLocal && hasFilled" class="text-12px text-secondary">
            <mark class="is-filled">蓝色下划线</mark>
            是填进去的内容，其余是审定原文
          </span>
          <ElSwitch v-model="showChinese" class="ml-auto" active-text="中文对照" />
        </div>
        <div class="letter-pair" :class="{ 'is-single': !showChinese }">
          <article class="mail" data-testid="letter-original">
            <template v-if="showingLocal">
              <p class="mail-label">
                {{ detail.local_language_label }}
                <StatusTag v-if="!detail.send_english" label="发这个" tone="done" />
              </p>
              <p class="mail-subject">{{ draft.subject_local }}</p>
              <pre>{{ localParts.before }}</pre>
              <PosterImage v-if="localParts.hasPoster" local />
              <pre v-if="localParts.after">{{ localParts.after }}</pre>
            </template>
            <template v-else>
              <p class="mail-label">
                英文（{{ detail.language_code }}）
                <StatusTag v-if="sendsEnglish" label="发这个" tone="done" />
              </p>
              <p class="mail-subject">{{ draft.subject }}</p>
              <template v-if="isSuper">
                <pre>{{ englishParts.before }}</pre>
                <PosterImage v-if="englishParts.hasPoster" />
                <pre v-if="englishParts.after">{{ englishParts.after }}</pre>
              </template>
              <!-- eslint-disable-next-line prettier/prettier 正文保留原样换行，标签之间不能多出空白 -->
              <pre v-else><template v-for="(piece, index) in pieces" :key="index"><mark v-if="piece.mark || piece.filled" :class="{ 'is-emphasis': piece.mark, 'is-filled': piece.filled }">{{ piece.text }}</mark><template v-else>{{ piece.text }}</template></template></pre>
            </template>
          </article>
          <article v-if="showChinese" class="mail is-chinese">
            <p class="mail-label">中文对照（只给你看，不会发出去）</p>
            <template v-if="draft.subject_zh || draft.body_zh">
              <p class="mail-subject">{{ draft.subject_zh }}</p>
              <template v-for="(part, index) in [splitAtPoster(draft.body_zh)]" :key="index">
                <pre>{{ part.before }}</pre>
                <p v-if="part.hasPoster" class="poster-words">
                  海报：{{
                    [detail.poster?.zh.kicker, detail.poster?.zh.headline, detail.poster?.zh.sub]
                      .filter(Boolean)
                      .join('；') || '人工改过，没有中文'
                  }}
                </p>
                <pre v-if="part.after">{{ part.after }}</pre>
              </template>
            </template>
            <p v-else class="text-secondary">没有中文对照</p>
          </article>
        </div>
      </template>
    </div>
  </section>
</template>

<style scoped lang="scss">
.letter-scroll {
  display: flex;
  min-height: 0;
  flex: 1;
  flex-direction: column;
  gap: 12px;
  overflow: auto;

  > * {
    flex: none;
  }
}

.letter-pair {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;

  &.is-single {
    grid-template-columns: minmax(0, 1fr);
  }
}

.mail {
  padding: 12px 16px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-control);

  &.is-chinese {
    background: var(--erp-color-subtle);
  }

  pre {
    margin: 0;
    font: inherit;
    line-height: 21px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
}

.poster-words {
  margin: 14px 0;
  padding: 8px 12px;
  border: 1px dashed var(--erp-color-border);
  border-radius: var(--erp-radius-control);
}

.mail-label {
  display: flex;
  min-height: 20px;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
}

.mail-subject {
  margin-bottom: 10px;
  font-weight: 600;
}

mark {
  color: inherit;
  background: none;

  &.is-emphasis {
    background: var(--erp-color-warning-border);
  }

  &.is-filled {
    color: var(--erp-color-info);
    font-weight: 600;
    text-decoration: underline;
    text-underline-offset: 3px;
  }
}

@media (max-width: 1100px) {
  .letter-pair {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
