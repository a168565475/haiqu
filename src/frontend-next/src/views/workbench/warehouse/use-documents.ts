import { computed, ref, shallowRef, watch } from 'vue';
import { getWarehouseActivity, getWarehouseDetail, getWarehouseItems } from '@/api/warehouseWorkbench';
import { workbenchErrorMessage } from '@/utils/workbench';
import type { PageMeta } from '@/types/referenceData';
import type { WarehouseActivity, WarehouseDetail, WarehouseDrill, WarehouseRow } from '@/types/warehouseWorkbench';
import { periodLabels, queueLabels } from '@/views/workbench/WarehouseWorkbenchDisplay';

export function drillTitle(view: WarehouseDrill) {
  if (view.type === 'activity') {
    return `${periodLabels[view.period]}${view.queue === 'all' ? '仓库收发' : queueLabels[view.queue].short}记录`;
  }
  if (view.type === 'items' && view.task) return `${view.task.number} · 待发料`;
  return `${queueLabels[view.queue].title}${view.type === 'detail' ? '明细' : ''}`;
}

/** 仓库单据逐级查看：清单 → 任务的领料单 → 单据明细，返回时回到原来那一页 */
export function useDocuments(initial: WarehouseDrill) {
  const trail = ref<Array<{ view: WarehouseDrill; page: number }>>([{ view: initial, page: 1 }]);
  const current = computed(() => trail.value[trail.value.length - 1]);
  const view = computed(() => current.value.view);
  const labels = computed(() => (view.value.queue === 'all' ? null : queueLabels[view.value.queue]));
  /** 发料先按生产任务列，点任务才看到领料单 */
  const taskList = computed(() => view.value.type === 'items' && view.value.queue === 'issue' && !view.value.task);
  const title = computed(() => drillTitle(view.value));

  const rows = shallowRef<WarehouseRow[]>([]);
  const records = shallowRef<WarehouseActivity | null>(null);
  const detail = shallowRef<WarehouseDetail | null>(null);
  const meta = shallowRef<PageMeta | null>(null);
  const error = ref('');
  const loading = ref(false);
  const revision = ref(0);

  function clear() {
    rows.value = [];
    records.value = null;
    detail.value = null;
    meta.value = null;
    error.value = '';
  }

  async function load(target: WarehouseDrill, page: number, signal: AbortSignal) {
    if (target.type === 'detail') {
      const data = await getWarehouseDetail({ queue: target.queue, kind: target.kind, id: target.id }, signal);
      if (!signal.aborted) detail.value = data;
      return;
    }
    if (target.type === 'activity') {
      const response = await getWarehouseActivity(target.period, target.queue, page, signal);
      if (signal.aborted) return;
      records.value = response.data;
      meta.value = response.meta;
      return;
    }
    const response = await getWarehouseItems(target.queue, target.task?.id, page, signal);
    if (signal.aborted) return;
    rows.value = response.data;
    meta.value = response.meta;
  }

  watch(
    [view, () => current.value.page, revision],
    async ([target, page], _previous, onCleanup) => {
      const request = new AbortController();
      onCleanup(() => request.abort());
      clear();
      loading.value = true;
      try {
        await load(target, page, request.signal);
      } catch (cause) {
        if (!request.signal.aborted) error.value = workbenchErrorMessage(cause, '加载仓库单据');
      } finally {
        if (!request.signal.aborted) loading.value = false;
      }
    },
    { immediate: true }
  );

  function open(next: WarehouseDrill) {
    trail.value.push({ view: next, page: 1 });
  }
  function back() {
    trail.value.pop();
  }
  function retry() {
    revision.value += 1;
  }
  function openRow(row: WarehouseRow) {
    const { value: from } = view;
    if (from.type !== 'items') return;
    if (taskList.value) open({ type: 'items', queue: from.queue, task: { id: row.id, number: row.task_number } });
    else open({ type: 'detail', queue: from.queue, kind: row.kind, id: row.id });
  }

  return {
    trail,
    current,
    view,
    labels,
    taskList,
    title,
    rows,
    records,
    detail,
    meta,
    error,
    loading,
    open,
    back,
    retry,
    openRow
  };
}

export type Documents = ReturnType<typeof useDocuments>;
