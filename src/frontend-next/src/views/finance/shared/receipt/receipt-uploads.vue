<script setup lang="ts">
import { ref } from 'vue';
import { isAxiosError } from 'axios';
import { discardReceiptUpload, fetchReceiptUploadContent, uploadReceiptFile } from '@/api/financeReceipts';
import type { ReceiptUpload } from '@/types/financeReceipts';
import ImagePreview from '../image-preview.vue';
import { loadMessage } from '../request-error';
import { useImagePreview } from '../use-image-preview';

/** 本次水单：上传后先是草稿，保存收款才绑定；放弃时由父表单调用 discardAll 清理 */
const props = defineProps<{ modelValue: ReceiptUpload[]; statementId: string; disabled?: boolean }>();
const emit = defineEmits<{
  'update:modelValue': [value: ReceiptUpload[]];
  busy: [value: boolean];
  pending: [value: boolean];
}>();

interface PendingUpload {
  key: string;
  file: File;
  error: string;
}
const MAX_BYTES = 20 * 1024 * 1024;
/** 服务端明确拒绝的文件，重试同一个文件没有意义 */
const rejectedCodes = ['FILE_INVALID', 'FILE_NOT_USABLE', 'SCANNER_UNAVAILABLE', 'STATEMENT_VOID'];
const scanProblems = ['PENDING', 'INFECTED', 'FAILED'];

const pending = ref<PendingUpload[]>([]);
const busy = ref(false);
const error = ref('');
const input = ref<HTMLInputElement>();

const message = (cause: unknown) =>
  loadMessage(cause, isAxiosError(cause) ? '请求结果尚未确认，请重试原上传。' : '上传未完成，请重试。');
const { preview, showPreview, hidePreview } = useImagePreview(cause => {
  error.value = message(cause);
});

function setBusy(value: boolean) {
  busy.value = value;
  emit('busy', value);
}

function setPending(value: PendingUpload[]) {
  pending.value = value;
  emit('pending', value.length > 0);
}

const dropPending = (key: string) => setPending(pending.value.filter(item => item.key !== key));

async function send(item: PendingUpload) {
  const result = await uploadReceiptFile(props.statementId, item.file, item.key);
  dropPending(item.key);
  if (result.status !== 'UNBOUND' && result.status !== 'DISCARD_PENDING') {
    throw new Error('上传已被绑定或清理，请刷新草稿核对。');
  }
  emit('update:modelValue', [...props.modelValue.filter(value => value.id !== result.id), result]);
  return result;
}

async function retry(item: PendingUpload) {
  if (busy.value || props.disabled) return;
  setBusy(true);
  item.error = '';
  error.value = '';
  try {
    await send(item);
  } catch (cause) {
    item.error = message(cause);
    const code = isAxiosError(cause) ? cause.response?.data?.error?.code : '';
    if (rejectedCodes.includes(code)) {
      error.value = item.error;
      dropPending(item.key);
    }
  } finally {
    setBusy(false);
  }
}

async function choose(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0];
  if (input.value) input.value.value = '';
  if (!file || props.disabled || busy.value) return;
  if (!/\.(jpe?g|png)$/i.test(file.name) || file.size <= 0 || file.size > MAX_BYTES) {
    error.value = '请选择 JPG/PNG 水单，单文件须大于 0 且不超过 20 MB（20×1024×1024 字节）。';
    return;
  }
  setPending([...pending.value, { key: crypto.randomUUID(), file, error: '' }]);
  await retry(pending.value.at(-1)!);
}

async function remove(upload: ReceiptUpload) {
  if (busy.value || props.disabled) return;
  setBusy(true);
  error.value = '';
  try {
    await discardReceiptUpload(upload.id);
    emit(
      'update:modelValue',
      props.modelValue.filter(item => item.id !== upload.id)
    );
  } catch (cause) {
    error.value = message(cause);
  } finally {
    setBusy(false);
  }
}

/** 逐条清理；中途失败时停下，已清理的不再恢复 */
async function discardEach(all: ReceiptUpload[]): Promise<void> {
  const [first, ...rest] = all;
  if (!first) return;
  await discardReceiptUpload(first.id);
  emit('update:modelValue', rest);
  await discardEach(rest);
}

/** 未确认的上传先用原键查明结果再清理，不能只丢掉页面上的记录 */
async function settlePending(items: PendingUpload[]): Promise<ReceiptUpload[]> {
  const [first, ...rest] = items;
  if (!first) return [];
  const result = await send(first);
  return [result, ...(await settlePending(rest))];
}

async function discardAll() {
  if (busy.value) return false;
  setBusy(true);
  error.value = '';
  try {
    const existing = [...props.modelValue];
    const settled = await settlePending([...pending.value]);
    await discardEach([...existing, ...settled]);
    return true;
  } catch (cause) {
    error.value = message(cause);
    return false;
  } finally {
    setBusy(false);
  }
}

async function show(upload: ReceiptUpload) {
  if (upload.status !== 'UNBOUND' || busy.value) return;
  setBusy(true);
  error.value = '';
  await showPreview(upload.original_name, () => fetchReceiptUploadContent(upload.id));
  setBusy(false);
}

defineExpose({ discardAll });
</script>

<template>
  <section class="flex-col gap-8px">
    <header class="flex-y-center gap-12px">
      <h3 class="text-14px font-600">本次水单</h3>
      <span class="text-secondary">JPG / PNG，单个不超过 20 MB</span>
      <ElButton
        class="ml-auto"
        type="primary"
        plain
        :disabled="disabled || busy || !statementId"
        :loading="busy"
        @click="input?.click()"
      >
        添加水单
      </ElButton>
      <input
        ref="input"
        type="file"
        accept=".jpg,.jpeg,.png"
        class="hidden"
        tabindex="-1"
        aria-label="选择水单文件"
        @change="choose"
      />
    </header>
    <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <p
      v-if="!modelValue.length && !pending.length"
      class="border-1 border-line rounded-6px border-dashed p-12px text-secondary"
    >
      尚未添加水单。上传完成后须保存收款才会绑定。
    </p>
    <div
      v-for="upload in modelValue"
      :key="upload.id"
      class="flex-y-center gap-12px border-1 border-line rounded-6px border-solid px-12px py-8px"
    >
      <strong class="min-w-0 break-all font-500">{{ upload.original_name }}</strong>
      <span v-if="upload.status === 'DISCARD_PENDING'" class="text-danger" role="alert">清理失败，待重试</span>
      <span v-if="scanProblems.includes(upload.scan_status)" class="text-danger" role="alert">
        {{ upload.scan_label }}
      </span>
      <ElButton
        class="ml-auto"
        link
        type="primary"
        :disabled="busy || upload.status !== 'UNBOUND'"
        @click="show(upload)"
      >
        预览
      </ElButton>
      <ElButton link type="danger" :disabled="disabled || busy" @click="remove(upload)">
        {{ upload.status === 'DISCARD_PENDING' ? '重试清理' : '移除' }}
      </ElButton>
    </div>
    <div
      v-for="item in pending"
      :key="item.key"
      class="flex-y-center gap-12px border-1 border-line rounded-6px border-solid px-12px py-8px"
    >
      <strong class="min-w-0 break-all font-500">{{ item.file.name }}</strong>
      <span class="text-secondary" role="alert">{{ item.error || '正在上传并核对扫描状态…' }}</span>
      <ElButton class="ml-auto" :disabled="disabled || busy" @click="retry(item)">重试原上传</ElButton>
    </div>
    <ImagePreview :image="preview" @close="hidePreview" />
  </section>
</template>
