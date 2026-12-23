import { computed, ref, shallowRef, watch } from 'vue';
import { getDirectorActivity, getDirectorDetail, getDirectorItems } from '@/api/workshopDirectorWorkbench';
import { workbenchErrorMessage } from '@/utils/workbench';
import type {
  DirectorActivity,
  DirectorDetail,
  DirectorJob,
  DirectorPage,
  DirectorSelection,
  DirectorWorkshop
} from '@/types/workshopDirectorWorkbench';
import { workshopName } from '@/views/workbench/WorkshopDirectorDisplay';

/** 明细窗口：计划清单或报工记录 → 某项作业计划，返回后仍在原来那一页 */
export function useDetails(props: { workshop: DirectorWorkshop; selection: DirectorSelection }) {
  const page = ref(1);
  const revision = ref(0);
  const selectedJob = ref<string | null>(null);
  const jobs = shallowRef<DirectorPage<DirectorJob[]> | null>(null);
  const records = shallowRef<DirectorPage<DirectorActivity> | null>(null);
  const detail = shallowRef<DirectorDetail | null>(null);
  const error = ref('');

  const detailId = computed(() => selectedJob.value ?? (props.selection.kind === 'detail' ? props.selection.id : null));
  const title = computed(() => {
    if (detailId.value) return `${workshopName[props.workshop]}作业计划明细`;
    return props.selection.kind === 'detail' ? '' : props.selection.title;
  });
  const meta = computed(() => jobs.value?.meta ?? records.value?.meta);

  async function load(signal: AbortSignal) {
    const { workshop, selection } = props;
    if (detailId.value) {
      const data = await getDirectorDetail(workshop, detailId.value, signal);
      if (!signal.aborted) detail.value = data;
      return;
    }
    if (selection.kind === 'items') {
      const data = await getDirectorItems(workshop, selection.category, selection.date, page.value, signal);
      if (!signal.aborted) jobs.value = data;
      return;
    }
    if (selection.kind === 'records') {
      const data = await getDirectorActivity(workshop, selection.period, page.value, signal);
      if (!signal.aborted) records.value = data;
    }
  }

  watch(
    [() => props.selection, detailId, page, revision],
    async (_values, _previous, onCleanup) => {
      const request = new AbortController();
      onCleanup(() => request.abort());
      detail.value = null;
      jobs.value = null;
      records.value = null;
      error.value = '';
      try {
        await load(request.signal);
      } catch (cause) {
        if (!request.signal.aborted) error.value = workbenchErrorMessage(cause, '加载车间明细');
      }
    },
    { immediate: true }
  );

  function retry() {
    revision.value += 1;
  }

  return { page, selectedJob, jobs, records, detail, error, title, meta, retry };
}
