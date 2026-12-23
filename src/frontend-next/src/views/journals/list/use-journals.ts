import { computed, onActivated, onDeactivated, ref, shallowRef, watch } from 'vue';
import { getJournalDay, journalError } from '@/api/workJournals';
import { useAuthStore } from '@/stores/auth';
import type { SavedJournalDay } from '@/types/workJournals';
import { shanghaiDate } from '@/views/attendance/attendancePresentation';
import { searchPattern, shiftDay } from './journal-text';

type JournalFailure = ReturnType<typeof journalError>;

/** 某一天的日志：读取、筛选、当前在看的一篇。失去权限时立即清空正文 */
export function useJournals() {
  const auth = useAuthStore();
  const permitted = computed(() => auth.user?.is_superuser || auth.hasPermission('wecom.view_workjournal'));
  const active = ref(true);
  const today = ref(shanghaiDate());
  const yesterday = computed(() => shiftDay(today.value, -1));
  const date = ref(yesterday.value);
  const department = ref('');
  const template = ref('');
  const keyword = ref('');
  const saved = shallowRef<SavedJournalDay>();
  const selectedId = ref('');
  const reading = ref(false);
  const statistics = ref(false);
  const loading = ref(false);
  const failure = ref<JournalFailure>();
  const revision = ref(0);

  const journals = computed(() => saved.value?.data ?? []);
  const templates = computed(() => {
    const named = journals.value.filter(row => row.template_id);
    return [...new Map(named.map(row => [row.template_id, row.template]))];
  });
  const departments = computed(() =>
    [...new Set(journals.value.flatMap(row => row.departments))].sort((a, b) => a.localeCompare(b, 'zh'))
  );
  const search = computed(() => searchPattern(keyword.value));
  const visible = computed(() => {
    const pattern = search.value;
    return journals.value.filter(row => {
      if (department.value && !row.departments.includes(department.value)) return false;
      if (template.value && row.template_id !== template.value) return false;
      return !pattern || pattern.test(row.author) || row.fields.some(field => pattern.test(field.text));
    });
  });
  const index = computed(() =>
    Math.max(
      0,
      visible.value.findIndex(row => row.id === selectedId.value)
    )
  );
  const current = computed(() => visible.value[index.value]);
  const denied = computed(() => !permitted.value || Boolean(failure.value?.denied));
  const hasFilter = computed(() => Boolean(department.value || template.value || keyword.value));

  function resetFilters() {
    department.value = '';
    template.value = '';
    keyword.value = '';
  }

  function choose(position: number) {
    const entry = visible.value[position];
    if (!entry) return;
    selectedId.value = entry.id;
    reading.value = true;
  }

  function refresh() {
    revision.value += 1;
  }

  function moveDay(offset: number) {
    date.value = shiftDay(date.value, offset);
  }

  function clearRecords() {
    saved.value = undefined;
    selectedId.value = '';
    reading.value = false;
    statistics.value = false;
  }

  function accessLost(error: JournalFailure) {
    clearRecords();
    failure.value = error;
  }

  function showDay(result: SavedJournalDay) {
    saved.value = result;
    if (selectedId.value && !result.data.some(row => row.id === selectedId.value)) {
      selectedId.value = '';
      reading.value = false;
    }
    if (!departments.value.includes(department.value)) department.value = '';
    if (!templates.value.some(([id]) => id === template.value)) template.value = '';
  }

  /** 切走时清空正文，返回后只在重新获准的记录中恢复原来选中的一篇 */
  function hideRecords(changed: boolean) {
    if (changed || !permitted.value) clearRecords();
    if (active.value) return;
    saved.value = undefined;
    statistics.value = false;
  }

  watch(
    [date, permitted, active, revision],
    async ([day, allow, shown, attempt], previous, onCleanup) => {
      hideRecords(day !== previous[0]);
      if (!allow || !shown) return;
      const request = new AbortController();
      onCleanup(() => request.abort());
      failure.value = undefined;
      loading.value = true;
      try {
        const version = attempt === previous[3] ? undefined : saved.value?.etag;
        const result = await getJournalDay(day, request.signal, version);
        if (!request.signal.aborted) showDay(result);
      } catch (error) {
        if (request.signal.aborted) return;
        failure.value = journalError(error);
        if (failure.value.denied) clearRecords();
      } finally {
        if (!request.signal.aborted) loading.value = false;
      }
    },
    { immediate: true }
  );
  watch([keyword, template, department], () => {
    if (!visible.value.some(row => row.id === selectedId.value)) selectedId.value = '';
    reading.value = false;
  });
  onDeactivated(() => {
    active.value = false;
  });
  onActivated(() => {
    today.value = shanghaiDate();
    active.value = true;
  });

  return {
    today,
    yesterday,
    date,
    department,
    template,
    keyword,
    saved,
    reading,
    statistics,
    loading,
    failure,
    journals,
    templates,
    departments,
    search,
    visible,
    index,
    current,
    denied,
    hasFilter,
    resetFilters,
    choose,
    refresh,
    moveDay,
    accessLost
  };
}
