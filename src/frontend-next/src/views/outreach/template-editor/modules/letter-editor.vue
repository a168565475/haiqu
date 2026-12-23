<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef } from 'vue';
import type { InputInstance } from 'element-plus';
import type { LetterVariantCode, TemplatePlaceholder } from '@/types/outreach';
import { languageLabel, variantLabel } from '../../templateDisplay';
import { TRANSLATABLE, fillExamples } from '../template-letters';
import { injectTemplateEditor } from '../use-template-editor';

const {
  detail,
  position,
  languages,
  addableLanguages,
  editable,
  busy,
  translating,
  editor,
  placeholders,
  currentLetter,
  englishLetter,
  currentIssues,
  dirty,
  select,
  hasLetter,
  resetEditor,
  saveLetter,
  removeLetter,
  translateAll
} = injectTemplateEditor();

const variants: LetterVariantCode[] = ['STANDARD', 'EXPLORATORY'];
/** 整段的填空只能放正文 */
const PARAGRAPHS = ['custom_paragraph', 'review_paragraph'];

const newLanguage = ref('');
const showPreview = ref(false);
const lastFocus = ref<'subject' | 'body'>('body');
const bodyInput = useTemplateRef<InputInstance>('bodyInput');
const subjectInput = useTemplateRef<InputInstance>('subjectInput');

const showOriginal = computed(() => position.language !== 'en' && Boolean(englishLetter.value));
const preview = computed(() => ({
  subject: fillExamples(editor.subject, placeholders.value),
  body: fillExamples(editor.body, placeholders.value)
}));
const forbidden = (item: TemplatePlaceholder) => position.variant === 'EXPLORATORY' && item.evidence_required;

async function addLanguage(code: string) {
  newLanguage.value = '';
  if (code) await select({ language: code, variant: 'STANDARD' });
}

async function insertPlaceholder(name: string) {
  const token = `{{${name}}}`;
  const field = PARAGRAPHS.includes(name) ? 'body' : lastFocus.value;
  const element = field === 'body' ? bodyInput.value?.textarea : subjectInput.value?.input;
  const text = editor[field];
  const start = element?.selectionStart ?? text.length;
  const end = element?.selectionEnd ?? text.length;
  editor[field] = text.slice(0, start) + token + text.slice(end);
  await nextTick();
  element?.focus();
  element?.setSelectionRange(start + token.length, start + token.length);
}
</script>

<template>
  <section
    class="min-h-0 min-w-0 flex-col gap-12px border-1 border-line rounded-8px border-solid bg-surface p-16px"
    aria-label="编辑这封信"
  >
    <div class="flex shrink-0 flex-wrap items-center gap-8px">
      <ElRadioGroup
        :model-value="position.language"
        aria-label="语言"
        @change="value => select({ language: String(value) })"
      >
        <ElRadioButton v-for="code in languages" :key="code" :value="code">{{ languageLabel(code) }}</ElRadioButton>
      </ElRadioGroup>
      <ElSelect
        v-if="editable"
        v-model="newLanguage"
        class="w-120px!"
        aria-label="添加语言"
        placeholder="+ 添加语言"
        filterable
        @change="addLanguage"
      >
        <ElOption v-for="code in addableLanguages" :key="code" :label="languageLabel(code)" :value="code" />
      </ElSelect>
      <ElButton
        v-if="editable && TRANSLATABLE.includes(position.language)"
        type="primary"
        plain
        :loading="!!translating"
        :disabled="busy"
        @click="translateAll"
      >
        {{ translating ? `翻译中 ${translating}` : 'AI 翻译' }}
      </ElButton>
      <div v-if="editable" class="ml-auto flex gap-8px">
        <ElButton v-if="currentLetter" :disabled="busy" @click="removeLetter">删除这封</ElButton>
        <ElButton v-if="dirty" :disabled="busy" @click="resetEditor">撤销修改</ElButton>
        <ElButton
          type="primary"
          data-testid="save-letter"
          :loading="busy && !translating"
          :disabled="!dirty || busy"
          @click="saveLetter"
        >
          保存这封
        </ElButton>
      </div>
      <span v-else class="ml-auto text-secondary">{{ detail?.approved_at ? '已审定' : '只能查看' }}</span>
    </div>

    <div class="editor-scroll">
      <div class="flex flex-wrap items-center gap-12px">
        <ElRadioGroup
          :model-value="position.variant"
          aria-label="版本"
          @change="value => select({ variant: value as LetterVariantCode })"
        >
          <ElRadio v-for="item in variants" :key="item" :value="item">
            {{ variantLabel[item] }}
            <span v-if="!hasLetter(item)" class="text-danger">（未写）</span>
          </ElRadio>
        </ElRadioGroup>
        <ElSwitch v-model="showPreview" class="ml-auto" active-text="用示例值预览" />
      </div>

      <ul v-if="currentIssues.length" class="list-disc pl-16px" data-testid="current-issues">
        <li
          v-for="(issue, index) in currentIssues"
          :key="index"
          :class="issue.level === 'error' ? 'text-danger' : 'text-warning'"
        >
          {{ issue.message }}
        </li>
      </ul>

      <div class="letter-grid" :class="{ 'has-side': showOriginal || showPreview }">
        <ElForm label-position="top" :disabled="!editable || busy" @submit.prevent>
          <ElFormItem label="标题">
            <ElInput ref="subjectInput" v-model="editor.subject" maxlength="250" @focus="lastFocus = 'subject'" />
          </ElFormItem>
          <div v-if="editable" class="mb-12px flex flex-wrap items-center gap-6px">
            <span class="text-12px text-secondary">点一下插入：</span>
            <ElTooltip
              v-for="item in placeholders"
              :key="item.name"
              :content="`${item.label}，例：${item.example}`"
              placement="top"
            >
              <button
                type="button"
                class="chip"
                :class="{ 'is-ai': item.filled_by === 'ai', 'is-forbidden': forbidden(item) }"
                :disabled="busy"
                @click="insertPlaceholder(item.name)"
              >
                {{ item.label.split('（')[0] }}
              </button>
            </ElTooltip>
          </div>
          <ElFormItem label="正文">
            <ElInput
              ref="bodyInput"
              v-model="editor.body"
              type="textarea"
              :autosize="{ minRows: 12, maxRows: 26 }"
              @focus="lastFocus = 'body'"
            />
          </ElFormItem>
          <ElFormItem label="重点句（选填）">
            <ElInput
              v-model="editor.emphasis"
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 6 }"
              placeholder="每行一句，从正文里复制，要一字不差；最多 6 句。审核页面会把这些句子标黄，提醒审核人重点看"
            />
          </ElFormItem>
        </ElForm>
        <div v-if="showOriginal || showPreview" class="min-w-0 flex-col gap-12px">
          <article v-if="showPreview" class="side-letter" data-testid="preview">
            <p class="text-12px text-secondary">示例值预览</p>
            <strong class="font-600">{{ preview.subject || '（无标题）' }}</strong>
            <pre>{{ preview.body }}</pre>
          </article>
          <article v-if="showOriginal && englishLetter" class="side-letter">
            <p class="text-12px text-secondary">英文原文</p>
            <strong class="font-600">{{ englishLetter.subject }}</strong>
            <pre>{{ englishLetter.body }}</pre>
          </article>
        </div>
      </div>
    </div>
  </section>
</template>

<style scoped lang="scss">
.editor-scroll {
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

.letter-grid {
  display: grid;
  align-items: start;
  gap: 16px;

  &.has-side {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  :deep(.el-form-item) {
    margin-bottom: 12px;
  }
}

.side-letter {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 16px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-control);
  background: var(--erp-color-subtle);

  pre {
    margin: 0;
    font: inherit;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
}

.chip {
  height: 24px;
  padding: 0 8px;
  border: 1px solid var(--erp-status-neutral-border);
  border-radius: var(--erp-radius-tag);
  color: var(--erp-status-neutral-text);
  background: var(--erp-status-neutral-background);
  font: inherit;
  font-size: 12px;
  cursor: pointer;

  &.is-ai {
    border-color: var(--erp-color-info-border);
    color: var(--erp-color-info);
    background: var(--erp-color-info-soft);
  }

  // 询问版不能提需要证据的内容
  &.is-forbidden {
    opacity: 0.5;
    text-decoration: line-through;
  }
}

@media (max-width: 1100px) {
  .letter-grid.has-side {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
