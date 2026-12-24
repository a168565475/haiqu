import type { PlanCategory } from './productionScheduling'

/** 菜单角标：键是菜单的 key，只有当前账号能办的菜单才有 */
export interface MenuTodos {
  counts: Record<string, number>
  /** 作业计划按车间计划分开的逾期任务数 */
  plans: Partial<Record<PlanCategory, number>>
}
