import type { PlanCategory } from '@/types/productionScheduling';

export interface PlanConfig {
  category: PlanCategory;
  title: string;
  workshop: string;
  /** 本车间以哪个计划日期为准 */
  date: string;
}

export const planConfigs: Record<string, PlanConfig> = {
  'workshop-metalworking-plan': { category: 'METAL', title: '金工计划', workshop: '金工车间', date: '金工回货日期' },
  'workshop-cutting-plan': { category: 'CUTTING', title: '裁剪计划', workshop: '车缝车间', date: '车缝回货日期' },
  'workshop-sewing-plan': { category: 'SEWING', title: '车缝计划', workshop: '车缝车间', date: '车缝回货日期' },
  'workshop-assembly-plan': { category: 'ASSEMBLY', title: '装配计划', workshop: '装配车间', date: '成品入库日期' }
};

export const planTabs = Object.entries(planConfigs).map(([routeName, { category, title }]) => ({
  routeName,
  category,
  label: title
}));
