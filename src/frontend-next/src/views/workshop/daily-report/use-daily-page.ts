import { ref, watch } from 'vue';
import { useAuthStore } from '@/stores/auth';
import type { WorkshopDailyTable } from '@/types/workshopDailyReport';
import { shanghaiToday } from '../report-form/report-rows';

export interface DailyTab {
  key: 'metal' | 'sewing' | 'assembly';
  label: string;
  tables: WorkshopDailyTable[];
}

export const tabs: DailyTab[] = [
  { key: 'metal', label: '金工日报', tables: ['metal'] },
  { key: 'sewing', label: '缝纫日报', tables: ['sewing-detail', 'sewing-orders'] },
  { key: 'assembly', label: '装配日报', tables: ['assembly'] }
];

/** 页签、日期和任务单号；输入单号停顿后才查询，切换页签时立即生效 */
export function useDailyPage() {
  const auth = useAuthStore();

  function canRead(tab: DailyTab) {
    if (auth.user?.is_superuser) return true;
    if (!auth.hasPermission('workshop_reporting.view_workreport')) return false;
    // 金工日报按排产核算，还要能看排产
    return tab.key !== 'metal' || auth.hasPermission('production_scheduling.view_productionschedule');
  }

  const active = ref(canRead(tabs[0]) ? tabs[0] : tabs[1]);
  const date = ref(shanghaiToday());
  const search = ref('');
  const taskNumber = ref('');

  watch(search, (value, _, onCleanup) => {
    const timer = window.setTimeout(() => {
      taskNumber.value = value.trim();
    }, 220);
    onCleanup(() => window.clearTimeout(timer));
  });

  function applySearch() {
    taskNumber.value = search.value.trim();
  }

  function select(tab: DailyTab) {
    active.value = tab;
    applySearch();
  }

  return { canRead, active, date, search, taskNumber, applySearch, select };
}
