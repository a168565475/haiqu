import type { RouteLocationNamedRaw } from 'vue-router';

const planRoutes: Record<string, string> = {
  METAL: 'workshop-metalworking-plan',
  CUTTING: 'workshop-cutting-plan',
  SEWING: 'workshop-sewing-plan',
  ASSEMBLY: 'workshop-assembly-plan'
};
/** 四个作业计划页共用这一项菜单权限 */
export const planMenu = 'workshop-metalworking-plan';

/** 某道工序的作业计划页；给了任务单号就只看那一张 */
export function planPage(category: string, taskNumber?: string): RouteLocationNamedRaw {
  return { name: planRoutes[category] ?? planMenu, ...(taskNumber ? { query: { search: taskNumber } } : {}) };
}

/** 晚 3 天 / 今天到期 / 还剩 5 天 */
export function dayTag(days: number | null) {
  if (days === null) return '日期待定';
  if (days < 0) return `晚 ${-days} 天`;
  return days === 0 ? '今天到期' : `还剩 ${days} 天`;
}

export function dayTone(days: number | null): 'late' | 'today' | 'normal' {
  if (days === null || days > 0) return 'normal';
  return days < 0 ? 'late' : 'today';
}
