import { computed, onBeforeUnmount, ref } from 'vue';
import { fetchWeeklyReport, fetchWorkbench, outreachErrorMessage } from '@/api/outreach';
import { onPageReturn } from '@/composables/usePageActive';
import { useAuthStore } from '@/stores/auth';
import type { WeeklyReportPage, WorkbenchSummary } from '@/types/outreach';
import { buildTasks } from './workbench-display';
import type { TaskKey } from './workbench-display';

const REFRESH_INTERVAL = 60_000;

export function useWorkbench() {
  const auth = useAuthStore();
  const can = (permission: string) => auth.hasPermission(permission);
  const canView = computed(() => can('outreach.view_leadcompany'));

  const data = ref<WorkbenchSummary | null>(null);
  const weekly = ref<WeeklyReportPage | null>(null);
  const loading = ref(false);
  const errorMessage = ref('');
  const tab = ref<TaskKey>('replies');
  let tabTouched = false;
  let timer: number | undefined;

  const tasks = computed(() => buildTasks(data.value));
  const doneCount = computed(() => tasks.value.filter(item => !item.count).length);

  /** 用户自己没选过时，停在第一个还有事要做的页签 */
  function pickTab() {
    if (!tabTouched) tab.value = tasks.value.find(item => item.count)?.key ?? 'replies';
  }

  function chooseTab(value: TaskKey) {
    tab.value = value;
    tabTouched = true;
  }

  async function load(quiet = false) {
    if (!quiet) loading.value = true;
    try {
      data.value = await fetchWorkbench();
      errorMessage.value = '';
      pickTab();
    } catch (error) {
      errorMessage.value = outreachErrorMessage(error);
    } finally {
      loading.value = false;
    }
  }

  async function loadWeekly() {
    if (!can('outreach.review_all_sequences')) return;
    try {
      weekly.value = await fetchWeeklyReport();
    } catch {
      weekly.value = null;
    }
  }

  function start() {
    if (!canView.value) return;
    load();
    loadWeekly();
    timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') load(true);
    }, REFRESH_INTERVAL);
  }

  // 去审核、回信后切回来，数量要跟着变
  onPageReturn(() => {
    if (canView.value) load(true);
  });
  onBeforeUnmount(() => window.clearInterval(timer));

  return {
    can,
    canView,
    data,
    weekly,
    loading,
    errorMessage,
    tab,
    tasks,
    doneCount,
    chooseTab,
    load,
    loadWeekly,
    start
  };
}
