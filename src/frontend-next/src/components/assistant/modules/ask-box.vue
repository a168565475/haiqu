<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { Close, Loading, Paperclip } from '@element-plus/icons-vue';
import { useAssistantStore } from '@/store/modules/assistant';
import { MAX_FILES, acceptedFiles, fileProblem, fileSize, isOriginal } from '../file-rules';

const assistant = useAssistantStore();
const route = useRoute();
const picker = ref<HTMLInputElement>();
const placeholder = computed(() => {
  if (!assistant.usable) return assistant.status?.reason;
  return assistant.about ? '接着这条消息问' : '想查什么，直接问';
});

async function submit() {
  const question = assistant.draft;
  if (!question.trim() || assistant.activeTurn || assistant.uploading) return;
  assistant.draft = '';
  // 没发出去就把字还回来；这时如果又打了新的字，不覆盖
  if (!(await assistant.send(question, route.path))) assistant.draft ||= question;
}

async function agreeToSendOriginals(names: string[]) {
  try {
    await ElMessageBox.confirm(
      `${names.join('、')}：PDF 和图片没法先遮掉客户名，会原样发给模型公司。`,
      '要原样发出吗？',
      { type: 'warning', confirmButtonText: '同意并上传', cancelButtonText: '不传了' }
    );
    return true;
  } catch {
    return false;
  }
}

async function add(files: File[]) {
  if (!assistant.usable || !assistant.status?.reads_files || !files.length) return;
  const originals = Boolean(assistant.status.reads_originals);
  const good = files.filter(file => {
    const problem = fileProblem(file, originals);
    if (problem) ElMessage.warning(`${file.name}：${problem}`);
    return !problem;
  });
  const room = Math.max(0, MAX_FILES - assistant.attachments.length);
  if (good.length > room) ElMessage.warning(`一次最多带 ${MAX_FILES} 个文件`);
  const chosen = good.slice(0, room);
  const raw = chosen.filter(file => isOriginal(file.name));
  const agreed = !raw.length || (await agreeToSendOriginals(raw.map(file => file.name)));
  chosen
    .filter(file => agreed || !isOriginal(file.name))
    .forEach(file => assistant.attach(file, agreed && isOriginal(file.name)));
}

function onPick(event: Event) {
  const input = event.target as HTMLInputElement;
  add([...(input.files ?? [])]);
  input.value = '';
}

function onPaste(event: ClipboardEvent) {
  const files = [...(event.clipboardData?.files ?? [])];
  if (!files.length || !assistant.status?.reads_files) return;
  event.preventDefault();
  add(files);
}

defineExpose({ add });

function onEnter(event: KeyboardEvent | Event) {
  const key = event as KeyboardEvent;
  // 输入法选字时的回车不发送
  if (key.shiftKey || key.isComposing || key.keyCode === 229) return;
  key.preventDefault();
  submit();
}
</script>

<template>
  <form class="ask-box" @submit.prevent="submit" @paste="onPaste">
    <ul v-if="assistant.attachments.length" class="mb-8px flex-col gap-4px text-13px" aria-label="要一起发的文件">
      <li v-for="item in assistant.attachments" :key="item.key" class="flex-y-center gap-6px">
        <ElIcon v-if="!item.id && !item.error" class="is-loading" aria-label="正在上传"><Loading /></ElIcon>
        <ElIcon v-else><Paperclip /></ElIcon>
        <span class="min-w-0 ellipsis-text" :title="item.name">{{ item.name }}</span>
        <span v-if="item.error" class="flex-none text-danger">{{ item.error }}</span>
        <span v-else class="flex-none text-secondary">{{ fileSize(item.size) }}</span>
        <ElButton
          text
          class="ml-auto"
          :icon="Close"
          :aria-label="`不带 ${item.name}`"
          title="不带这个"
          @click="assistant.detach(item.key)"
        />
      </li>
    </ul>
    <ElInput
      v-model="assistant.draft"
      type="textarea"
      resize="none"
      maxlength="2000"
      :autosize="{ minRows: 2, maxRows: 8 }"
      :disabled="!assistant.usable"
      :placeholder="placeholder"
      aria-label="问题"
      @keydown.enter="onEnter"
    />
    <div class="mt-8px flex items-center justify-end">
      <template v-if="assistant.status?.reads_files">
        <input
          ref="picker"
          type="file"
          class="hidden"
          multiple
          :accept="acceptedFiles(assistant.status.reads_originals)"
          @change="onPick"
        />
        <ElButton class="mr-auto" :icon="Paperclip" :disabled="!assistant.usable" @click="picker?.click()">
          选文件
        </ElButton>
      </template>
      <ElButton v-if="assistant.activeTurn" @click="assistant.stop()">停止</ElButton>
      <ElButton
        v-else
        type="primary"
        native-type="submit"
        :loading="assistant.sending"
        :disabled="!assistant.usable || !assistant.draft.trim() || assistant.uploading"
      >
        发送
      </ElButton>
    </div>
  </form>
</template>

<style scoped lang="scss">
.ask-box {
  flex: none;
  padding: 12px 16px;
  border-top: 1px solid var(--erp-color-border);
}
</style>
