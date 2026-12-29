import { computed, onBeforeUnmount, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { fetchPackagingKinds, skipPackagingKind } from '@/api/packagingKinds';
import type { PackagingKind, PackagingKindTask } from '@/api/packagingKinds';
import { apiErrorMessage } from '@/utils/api-error';

export interface KindRow {
  key: string;
  taskId: string;
  taskNumber: string;
  name: string;
  /** 谁点了“这单不要”；空表示还没定 */
  skippedBy: string;
}

interface KindContext {
  selectedTasks: Readonly<Ref<string[]>>;
  /** 明细一更新就跟着变，加进来的要从清单里去掉 */
  etag: Readonly<Ref<string>>;
}

const rowOf = (task: PackagingKindTask, name: string, skippedBy = ''): KindRow => ({
  key: `${task.production_task_id}:${name}`,
  taskId: task.production_task_id,
  taskNumber: task.task_number,
  name,
  skippedBy
});

/** 所选任务单的 BOM 里没录的常用包材：只提醒，不拦采购 */
export function usePackagingKinds({ selectedTasks, etag }: KindContext) {
  const kinds = ref<PackagingKind[]>([]);
  const tasks = ref<PackagingKindTask[]>([]);
  const error = ref('');
  const saving = ref(false);
  let latest = 0;

  const rows = computed(() => [
    ...tasks.value.flatMap(task => task.missing.map(name => rowOf(task, name))),
    ...tasks.value.flatMap(task => task.skipped.map(item => rowOf(task, item.name, item.by)))
  ]);
  const missingCount = computed(() => rows.value.filter(row => !row.skippedBy).length);

  async function load() {
    latest += 1;
    const request = latest;
    error.value = '';
    if (!selectedTasks.value.length) {
      tasks.value = [];
      return;
    }
    try {
      const status = await fetchPackagingKinds(selectedTasks.value);
      if (request !== latest) return;
      kinds.value = status.kinds;
      tasks.value = status.tasks;
    } catch (cause) {
      if (request !== latest) return;
      tasks.value = [];
      error.value = apiErrorMessage(cause, { fallback: '没读到 BOM 里缺哪些包材。' });
    }
  }

  async function skip(row: KindRow, skipped: boolean) {
    if (saving.value) return;
    saving.value = true;
    error.value = '';
    try {
      const status = await skipPackagingKind(row.taskId, row.name, skipped);
      const updated = new Map(status.tasks.map(task => [task.production_task_id, task]));
      tasks.value = tasks.value.map(task => updated.get(task.production_task_id) ?? task);
    } catch (cause) {
      error.value = apiErrorMessage(cause, { fallback: '没有保存成功，请再试一次。' });
    } finally {
      saving.value = false;
    }
  }

  watch([() => selectedTasks.value.join(','), etag], load, { immediate: true });
  onBeforeUnmount(() => {
    latest += 1;
  });

  return { kinds, rows, missingCount, error, saving, load, skip };
}
