<script setup lang="ts">
import { ref } from 'vue';
import { Close, Document, Promotion } from '@element-plus/icons-vue';
import { fileSize } from '../assistant-display';
import { ATTACHMENT_MAX } from '../use-question-draft';
import type { QuestionDraft } from '../use-question-draft';

/** 新对话和继续问共用的输入区 */
const props = defineProps<{
  state: QuestionDraft;
  canWeb: boolean;
  placeholder: string;
  submitText: string;
  rows: { paste: number; min: number; max: number };
  alwaysPaste?: boolean;
  disabled?: boolean;
}>();
const emit = defineEmits<{ submit: [] }>();
const { draft, uploading, sending, errorText, removeFile, uploadFiles } = props.state;
const fileInput = ref<HTMLInputElement>();

function onFile(event: Event) {
  const input = event.target as HTMLInputElement;
  const picked = Array.from(input.files ?? []);
  // 清空后才能再次选同一个文件
  input.value = '';
  uploadFiles(picked);
}
</script>

<template>
  <div class="flex-col gap-10px">
    <ElAlert v-if="errorText" type="error" show-icon :closable="false" :title="errorText" />
    <ElInput
      v-if="draft.showPaste || alwaysPaste"
      v-model="draft.attachment"
      type="textarea"
      :rows="rows.paste"
      :maxlength="ATTACHMENT_MAX"
      placeholder="客户来信 / 资料"
      aria-label="客户来信或资料"
    />
    <ElInput
      v-model="draft.question"
      type="textarea"
      :autosize="{ minRows: rows.min, maxRows: rows.max }"
      maxlength="4000"
      :placeholder="placeholder"
      aria-label="问题"
      :disabled="disabled"
      @keydown.ctrl.enter="emit('submit')"
      @keydown.meta.enter="emit('submit')"
    />
    <ul v-if="draft.files.length" class="flex flex-wrap gap-8px" aria-label="已选文件">
      <li
        v-for="file in draft.files"
        :key="file.id"
        class="max-w-280px flex-y-center gap-6px border-1 border-line rounded-6px border-solid px-8px py-3px text-12px"
      >
        <img v-if="file.preview" :src="file.preview" alt="" class="size-22px shrink-0 rounded-4px object-cover" />
        <ElIcon v-else><Document /></ElIcon>
        <span class="min-w-0 ellipsis-text" :title="file.filename">{{ file.filename }}</span>
        <span class="shrink-0 text-secondary">{{ fileSize(file.size) }}</span>
        <button
          type="button"
          class="size-20px flex-center shrink-0 text-secondary hover:text-ink"
          :aria-label="`移除 ${file.filename}`"
          @click="removeFile(file.id)"
        >
          <ElIcon><Close /></ElIcon>
        </button>
      </li>
    </ul>
    <div class="flex flex-wrap items-center gap-12px">
      <ElButton v-if="!alwaysPaste" @click="draft.showPaste = !draft.showPaste">
        {{ draft.showPaste ? '收起资料' : '粘贴资料' }}
      </ElButton>
      <ElButton class="ml-0!" :loading="uploading" @click="fileInput?.click()">上传文件</ElButton>
      <ElSwitch v-if="canWeb" v-model="draft.use_web" active-text="联网查" />
      <span class="text-12px text-secondary">可直接粘贴截图；最多 6 个文件，每个 10 MB</span>
      <ElButton
        class="ml-auto"
        type="primary"
        :icon="Promotion"
        :loading="sending"
        :disabled="disabled || uploading"
        @click="emit('submit')"
      >
        {{ submitText }}
      </ElButton>
    </div>
    <input
      ref="fileInput"
      type="file"
      accept=".pdf,.png,.jpg,.jpeg,.webp,.docx,.xlsx,.xls,.txt,.md,.csv"
      multiple
      hidden
      @change="onFile"
    />
  </div>
</template>
