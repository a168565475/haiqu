import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { isAxiosError } from 'axios';
import { fetchReturnSources, fetchReturnTasks, registerMaterialReturn } from '@/api/materialReturns';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { createClientUuid } from '@/utils/clientUuid';
import { workbenchErrorMessage } from '@/utils/workbench';
import type { ReturnRegistration, ReturnSource, ReturnTask } from '@/types/materialReturn';
import { lineError, newLine, payloadLine, refreshLine } from './return-line';
import type { ReturnDraftLine } from './return-line';

/** 生产任务单的搜索选择 */
export function useReturnTasks() {
  const tasks = ref<ReturnTask[]>([]);
  const searchingTasks = ref(false);
  const taskError = ref('');
  let latest = 0;

  async function searchTasks(search = '') {
    latest += 1;
    const query = latest;
    searchingTasks.value = true;
    taskError.value = '';
    try {
      const result = await fetchReturnTasks(search);
      if (query === latest) tasks.value = result;
    } catch (cause) {
      if (query === latest) taskError.value = workbenchErrorMessage(cause, '查询生产任务');
    } finally {
      if (query === latest) searchingTasks.value = false;
    }
  }

  return { tasks, searchingTasks, taskError, searchTasks };
}

export function useReturnForm() {
  const router = useRouter();
  const taskId = ref('');
  const sources = ref<ReturnSource[]>([]);
  const etag = ref('');
  const loading = ref(false);
  const saving = ref(false);
  const error = ref('');
  const lines = ref<ReturnDraftLine[]>([]);
  /** 已发出的登记。结果不明时原样保留，只能用同一编号和内容重试 */
  const submitted = ref<{ payload: ReturnRegistration; etag: string }>();
  const locked = computed(() => saving.value || Boolean(submitted.value));
  /** 已经登记成功 */
  const registered = ref(false);

  const { markSaved } = useUnsavedChanges(() => ({
    task: taskId.value,
    lines: lines.value.map(row => [row.source_id, row.quantity, row.zoneKey, row.weight_quantity])
  }));

  async function loadSources() {
    const task = taskId.value;
    etag.value = '';
    error.value = '';
    loading.value = true;
    try {
      const result = await fetchReturnSources(task);
      if (task !== taskId.value) return;
      sources.value = result.rows;
      etag.value = result.etag;
      const current = new Map(result.rows.map(row => [row.source_id, row]));
      lines.value = lines.value.map(row => refreshLine(row, current.get(row.source_id)));
      if (!etag.value) error.value = '没有取得可退数量的版本，请重新读取。';
    } catch (cause) {
      if (task === taskId.value) error.value = workbenchErrorMessage(cause, '读取可退材料');
    } finally {
      if (task === taskId.value) loading.value = false;
    }
  }

  async function changeTask(task: string) {
    if (task === taskId.value) return;
    if (lines.value.length) {
      try {
        await ElMessageBox.confirm('切换后会清空这张单已选的材料和退料数量。', '切换生产任务单', {
          confirmButtonText: '切换任务',
          cancelButtonText: '保留当前任务'
        });
      } catch (action) {
        if (action === 'cancel' || action === 'close') return;
        throw action;
      }
    }
    taskId.value = task;
    sources.value = [];
    lines.value = [];
    loadSources();
  }

  function applySelection(checked: Set<string>) {
    const keep = lines.value.filter(row => checked.has(row.source_id));
    const existing = new Set(keep.map(row => row.source_id));
    const added = sources.value.filter(row => checked.has(row.source_id) && !existing.has(row.source_id));
    lines.value = [...keep, ...added.map(newLine)];
  }

  function removeLine(sourceId: string) {
    lines.value = lines.value.filter(line => line.source_id !== sourceId);
  }

  async function handleRejected(cause: unknown, status?: number) {
    if (!status || status < 400 || status >= 500) {
      error.value = '尚未收到登记结果，请点击「重试登记」核对同一笔退料。';
      return;
    }
    submitted.value = undefined;
    const message = workbenchErrorMessage(cause, '登记退料', true);
    if (status !== 412 && status !== 409) {
      error.value = message;
      return;
    }
    await loadSources();
    error.value = etag.value ? `${message} 已更新可退数量，请核对后再登记。` : `${message} ${error.value}`;
  }

  async function submit() {
    if (saving.value || !lines.value.length || !etag.value) return;
    if (!submitted.value) {
      const invalid = lines.value.find(row => lineError(row));
      if (invalid) {
        error.value = `${invalid.material_name}（${invalid.issue_number}）：${lineError(invalid)}`;
        return;
      }
      submitted.value = {
        etag: etag.value,
        payload: { task_id: taskId.value, request_id: createClientUuid(), lines: lines.value.map(payloadLine) }
      };
    }
    saving.value = true;
    error.value = '';
    try {
      const result = await registerMaterialReturn(submitted.value.payload, submitted.value.etag);
      ElMessage.success(`退料已入库，退料单号 ${result.return_number}。`);
      markSaved();
      registered.value = true;
      await router.replace({ name: 'material-returns' });
    } catch (cause) {
      await handleRejected(cause, isAxiosError(cause) ? cause.response?.status : undefined);
    } finally {
      saving.value = false;
    }
  }

  return {
    taskId,
    sources,
    etag,
    loading,
    saving,
    error,
    lines,
    submitted,
    registered,
    locked,
    loadSources,
    changeTask,
    applySelection,
    removeLine,
    submit
  };
}
