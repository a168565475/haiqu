<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import { injectSequenceReview } from '../use-sequence-review';

/** 选第几封、改信、翻译、AI 检查 */
const {
  detail,
  generation,
  draft,
  step,
  busy,
  dirty,
  editing,
  reviewing,
  isSuper,
  editedLetters,
  startEdit,
  saveLetter,
  setSendEnglish,
  retranslate,
  aiCheck
} = injectSequenceReview();

const translateFailed = computed(() => (generation.value?.warnings ?? []).some(line => line.startsWith('翻译成')));
const canTranslate = computed(() => reviewing.value && (detail.value?.local_language || translateFailed.value));

const sentLabel = computed(() => {
  const item = draft.value;
  if (!item) return '';
  if (item.sent_at) return `${formatDateTime(item.sent_at)} 已发出`;
  if (item.message_status) return item.message_status_label;
  if (!isSuper.value) return `第 ${item.day_offset} 天发`;
  return item.step_number === 1 ? '通过后马上发' : `隔 ${generation.value?.super?.wait_days} 个工作日，没回复才发`;
});
</script>

<template>
  <div v-if="detail" class="flex flex-wrap items-center gap-8px">
    <ElRadioGroup v-model="step" aria-label="第几封">
      <ElRadioButton v-for="item in detail.drafts" :key="item.step_number" :value="item.step_number">
        第 {{ item.step_number }} 封
      </ElRadioButton>
    </ElRadioGroup>
    <span class="text-secondary">{{ sentLabel }}</span>
    <StatusTag v-if="editedLetters.includes(step)" label="人工改过" tone="neutral" />
    <div v-if="reviewing" class="ml-auto flex flex-wrap gap-8px">
      <template v-if="editing">
        <ElButton :disabled="busy === 'letter'" @click="editing = false">取消</ElButton>
        <ElButton type="primary" :loading="busy === 'letter'" :disabled="!!busy" @click="saveLetter">保存这封</ElButton>
      </template>
      <template v-else>
        <ElSelect
          v-if="detail.local_language"
          class="w-120px!"
          aria-label="发哪种语言"
          :model-value="detail.send_english"
          :disabled="!!busy"
          @change="setSendEnglish"
        >
          <ElOption :value="false" :label="`发${detail.local_language_label}版`" />
          <ElOption :value="true" label="发英文版" />
        </ElSelect>
        <ElButton v-if="canTranslate" :disabled="!!busy" :loading="busy === 'translate'" @click="retranslate">
          重新翻译
        </ElButton>
        <ElButton :disabled="!!busy || dirty" :loading="busy === 'check'" @click="aiCheck">
          {{ detail.ai_check ? '重新检查' : 'AI 检查' }}
        </ElButton>
        <ElButton v-if="draft" :disabled="!!busy || dirty" @click="startEdit">修改这封</ElButton>
      </template>
    </div>
  </div>
</template>
