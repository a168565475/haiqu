<script setup lang="ts">
import { useTemplateRef, watch } from 'vue';
import { ArrowLeft, ArrowRight } from '@element-plus/icons-vue';
import type { WorkJournal } from '@/types/workJournals';
import { shanghaiDateTime } from '@/views/attendance/attendancePresentation';
import { segments, timestamp } from '../journal-text';

/** 日志正文，按原文换行显示，搜索词标出来 */
const props = defineProps<{ journal: WorkJournal; index: number; total: number; pattern: RegExp | null }>();
const emit = defineEmits<{ choose: [position: number]; back: [] }>();
const paper = useTemplateRef<HTMLElement>('paper');

watch(
  () => [props.journal, props.pattern],
  () => {
    if (!paper.value) return;
    paper.value.scrollTop = 0;
    paper.value.querySelector('mark')?.scrollIntoView?.({ block: 'nearest' });
  },
  { flush: 'post' }
);
</script>

<template>
  <article class="journal-detail" aria-label="日志正文">
    <header class="flex flex-wrap items-start gap-12px border-b-1 border-line border-solid px-20px py-12px">
      <ElButton class="back" :icon="ArrowLeft" @click="emit('back')">列表</ElButton>
      <div class="min-w-0 flex-1 break-words">
        <h2 class="text-16px font-600 leading-24px">{{ journal.template }}</h2>
        <p class="flex flex-wrap gap-x-12px text-secondary">
          <strong class="text-ink font-600">{{ journal.author }}</strong>
          <span v-if="journal.departments.length">{{ journal.departments.join(' / ') }}</span>
          <time :datetime="timestamp(journal.submitted_at)">
            {{ shanghaiDateTime(timestamp(journal.submitted_at)).slice(0, 16) }} 提交
          </time>
        </p>
      </div>
      <nav class="flex items-center gap-8px" aria-label="切换日志">
        <span class="text-secondary tabular-nums">{{ index + 1 }} / {{ total }}</span>
        <ElButton
          aria-label="上一篇"
          title="上一篇"
          :icon="ArrowLeft"
          :disabled="!index"
          @click="emit('choose', index - 1)"
        />
        <ElButton
          class="!ml-0"
          aria-label="下一篇"
          title="下一篇"
          :icon="ArrowRight"
          :disabled="index + 1 === total"
          @click="emit('choose', index + 1)"
        />
      </nav>
    </header>
    <div ref="paper" class="min-h-0 flex-1 overflow-auto px-20px py-16px" tabindex="0">
      <section v-for="(field, fieldIndex) in journal.fields" :key="fieldIndex" class="answer">
        <h3 class="font-600">{{ field.title }}</h3>
        <p>
          <template v-for="(part, partIndex) in segments(field.text, pattern)" :key="partIndex">
            <mark v-if="partIndex % 2">{{ part }}</mark>
            <template v-else>{{ part }}</template>
          </template>
        </p>
      </section>
      <p v-if="!journal.fields.length" class="text-secondary">此条汇报未返回正文字段。</p>
    </div>
  </article>
</template>

<style scoped lang="scss">
.journal-detail {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

.back {
  display: none;
}

.answer {
  max-width: 74em;
  overflow-wrap: anywhere;

  & + & {
    margin-top: 20px;
  }

  p {
    margin-top: 4px;
    font-size: 15px;
    line-height: 26px;
    white-space: pre-wrap;
  }

  mark {
    color: inherit;
    background: var(--erp-color-warning-soft);
  }
}
</style>
