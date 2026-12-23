import { ref, watch } from 'vue';
import type { Ref } from 'vue';
import { fetchScheduleProgressStatuses } from '@/api/workshopReporting';
import type { ProductionSchedule } from '@/types/productionScheduling';
import type { ScheduleProgressStatus } from '@/types/workshopReporting';

/** 列表换一批数据就重新取这批排产的进度；进度取不到不影响列表本身 */
export function useScheduleProgress(rows: Ref<ProductionSchedule[]>) {
  /** 完成订单的四项门槛 */
  const progressBySchedule = ref<Record<string, ScheduleProgressStatus['progress']>>({});
  /** 列表展示的总进度和各工序进度 */
  const displayProgressBySchedule = ref<Record<string, ScheduleProgressStatus>>({});
  const progressLoadFailed = ref(false);
  let latest = 0;

  watch(rows, async schedules => {
    latest += 1;
    const request = latest;
    progressBySchedule.value = {};
    displayProgressBySchedule.value = {};
    progressLoadFailed.value = false;
    if (!schedules.length) return;
    try {
      const items = await fetchScheduleProgressStatuses({ schedule_ids: schedules.map(item => item.id).join(',') });
      if (request !== latest) return;
      progressBySchedule.value = Object.fromEntries(items.map(item => [item.schedule_id, item.progress]));
      displayProgressBySchedule.value = Object.fromEntries(items.map(item => [item.schedule_id, item]));
    } catch {
      if (request === latest) progressLoadFailed.value = true;
    }
  });

  return { progressBySchedule, displayProgressBySchedule, progressLoadFailed };
}

export type ScheduleProgress = ReturnType<typeof useScheduleProgress>;
