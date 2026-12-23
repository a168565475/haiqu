import { onBeforeUnmount, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { outreachErrorMessage, uploadAssistantFile } from '@/api/outreach';
import type { AssistantFileRef, AssistantUpload } from '@/types/outreach';

export const ATTACHMENT_MAX = 12000;
const MAX_FILES = 6;
const MAX_FILE_SIZE = 10 * 1024 * 1024;
const IMAGE_SUFFIX: Record<string, string> = { 'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp' };

export type PendingFile = AssistantFileRef & { kind: 'pdf' | 'image'; preview: string };

/** 正在写的一个问题：文字、资料、文件、要不要联网。新对话和继续问各有一份 */
export function useQuestionDraft() {
  const draft = reactive({
    question: '',
    attachment: '',
    use_web: false,
    showPaste: false,
    files: [] as PendingFile[]
  });
  const uploading = ref(false);
  const sending = ref(false);
  const errorText = ref('');

  function clearFiles() {
    draft.files.forEach(file => URL.revokeObjectURL(file.preview));
    draft.files = [];
  }

  function removeFile(id: string) {
    const file = draft.files.find(item => item.id === id);
    if (file) URL.revokeObjectURL(file.preview);
    draft.files = draft.files.filter(item => item.id !== id);
  }

  function clear() {
    draft.question = '';
    draft.attachment = '';
    clearFiles();
  }

  /** Word、Excel、文本由后端转成文字，接在资料后面 */
  function appendText(result: Extract<AssistantUpload, { kind: 'text' }>) {
    const before = draft.attachment.trim();
    const joined = `${before ? `${before}\n\n` : ''}【${result.filename}】\n${result.text}`;
    draft.attachment = joined.slice(0, ATTACHMENT_MAX);
    draft.showPaste = true;
    if (result.truncated || joined.length > ATTACHMENT_MAX) {
      ElMessage.warning(`资料最多 ${ATTACHMENT_MAX} 字，后面的没放进去`);
    }
  }

  /** 逐个上传，文字资料才能按选择的顺序接起来 */
  async function uploadNext([file, ...rest]: File[]): Promise<void> {
    if (!file) return;
    if (file.size > MAX_FILE_SIZE) ElMessage.warning(`${file.name} 超过 10 MB`);
    else {
      const result = await uploadAssistantFile(file);
      if (result.kind === 'text') appendText(result);
      else if (draft.files.length >= MAX_FILES) {
        ElMessage.warning(`一次最多 ${MAX_FILES} 个文件`);
        return;
      } else {
        const { id, filename, size, kind } = result;
        draft.files.push({ id, filename, size, kind, preview: kind === 'image' ? URL.createObjectURL(file) : '' });
      }
    }
    await uploadNext(rest);
  }

  async function uploadFiles(picked: File[]) {
    if (!picked.length || uploading.value) return;
    uploading.value = true;
    try {
      await uploadNext(picked);
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    } finally {
      uploading.value = false;
    }
  }

  /** 截图可以直接粘贴；粘贴的是文字时照常进输入框 */
  function onPaste(event: ClipboardEvent) {
    const images = Array.from(event.clipboardData?.items ?? [])
      .filter(item => item.kind === 'file' && item.type in IMAGE_SUFFIX)
      .flatMap(item => item.getAsFile() ?? []);
    if (!images.length) return;
    event.preventDefault();
    const stamp = new Date().toTimeString().slice(0, 8).replace(/:/g, '');
    uploadFiles(
      images.map((file, index) => {
        const order = images.length > 1 ? `-${index + 1}` : '';
        return new File([file], `截图-${stamp}${order}.${IMAGE_SUFFIX[file.type]}`, { type: file.type });
      })
    );
  }

  /** 提交成功返回结果，由调用的一方清空；失败时原因留在输入框上方，写好的内容不动 */
  async function send<T>(task: () => Promise<T>): Promise<T | null> {
    sending.value = true;
    errorText.value = '';
    try {
      return await task();
    } catch (error) {
      errorText.value = outreachErrorMessage(error);
      return null;
    } finally {
      sending.value = false;
    }
  }

  onBeforeUnmount(clearFiles);

  return { draft, uploading, sending, errorText, clear, removeFile, uploadFiles, onPaste, send };
}

export type QuestionDraft = ReturnType<typeof useQuestionDraft>;
