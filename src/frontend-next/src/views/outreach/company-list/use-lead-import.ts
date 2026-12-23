import { computed, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { downloadImportTemplate, importAction, outreachErrorMessage, updateImport, uploadImport } from '@/api/outreach';
import type { ImportBatchDetail, ImportGroup, Versioned } from '@/types/outreach';

interface ImportOptions {
  visible: Ref<boolean>;
  defaultOwnerId: () => string;
  onImported: (batch: ImportBatchDetail) => void;
}

/** 导入名单：上传后由后端逐行判断，改列对应或处理方式都会重新判断一次，确认后才写入 */
export function useLeadImport({ visible, defaultOwnerId, onImported }: ImportOptions) {
  const ownerId = ref('');
  const file = ref<File | null>(null);
  const batch = ref<ImportBatchDetail | null>(null);
  const etag = ref('');
  const busy = ref(false);
  const errorText = ref('');
  const imported = computed(() => batch.value?.status === 'IMPORTED');

  watch(visible, open => {
    if (!open) return;
    ownerId.value = defaultOwnerId();
    file.value = null;
    batch.value = null;
    etag.value = '';
    errorText.value = '';
  });

  async function run<T>(work: () => Promise<T>): Promise<T | undefined> {
    busy.value = true;
    errorText.value = '';
    try {
      return await work();
    } catch (error) {
      errorText.value = outreachErrorMessage(error);
      return undefined;
    } finally {
      busy.value = false;
    }
  }

  function apply(result: Versioned<ImportBatchDetail>) {
    batch.value = result.data;
    etag.value = result.etag || '';
  }

  async function upload() {
    const picked = file.value;
    if (!picked) {
      ElMessage.warning('请选择文件');
      return;
    }
    const result = await run(() => uploadImport(picked, ownerId.value || undefined));
    if (result) apply(result);
  }

  async function save(payload: Parameters<typeof updateImport>[1]) {
    const current = batch.value;
    if (!current) return;
    const result = await run(() => updateImport(current.id, payload, etag.value));
    if (result) apply(result);
  }

  const changeMapping = (field: string, column: number | null | undefined) =>
    save({ mapping: { ...batch.value?.mapping, [field]: column ?? null } });

  const decide = (group: Pick<ImportGroup, 'index'>, decision: string) =>
    save({ decisions: { ...batch.value?.decisions, [String(group.index)]: decision } });

  const changeSource = (value: string) => save({ source_channel_id: value || null });

  async function changeOwner(value: string) {
    if (value) await save({ owner_id: value });
  }

  async function confirm() {
    const current = batch.value;
    if (!current) return;
    const result = await run(() => importAction(current.id, 'confirm', etag.value));
    if (!result) return;
    apply(result);
    ElMessage.success('已导入');
    onImported(result.data);
  }

  async function cancel() {
    const current = batch.value;
    if (current && !imported.value) {
      await run(() => importAction(current.id, 'cancel', etag.value));
      // 窗口马上关闭，放弃失败的原因只能用提示告诉用户
      if (errorText.value) ElMessage({ type: 'error', message: errorText.value, duration: 8000, showClose: true });
    }
    visible.value = false;
  }

  const template = () => run(downloadImportTemplate);

  return {
    ownerId,
    file,
    batch,
    busy,
    errorText,
    imported,
    upload,
    changeMapping,
    decide,
    changeSource,
    changeOwner,
    confirm,
    cancel,
    template
  };
}
