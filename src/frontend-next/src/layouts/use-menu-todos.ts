import type { RouteLocationRaw } from 'vue-router';
import type { MenuItem } from '@/config/sidebarMenu';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import { planTabs } from '@/views/workshop/plan-list/plan-config';

/** 菜单上的数字只提醒有几件要办，点进去不加筛选：自动筛过的列表会让人以为单子没了 */
export function useMenuTodos() {
  const store = useMenuTodoStore();

  const countOf = (item: MenuItem) => store.counts[item.key] ?? 0;
  const countText = (item: MenuItem) => (countOf(item) > 99 ? '99+' : String(countOf(item)));
  const hasTodo = (module: MenuItem) => (module.children ?? [module]).some(item => countOf(item) > 0);

  /** 作业计划一个菜单管四张计划，直接打开有逾期的那张 */
  function linkTo(item: MenuItem): RouteLocationRaw {
    const late = item.key === 'workshop-internal-plan' && planTabs.find(tab => store.plans[tab.category]);
    return late ? { ...item.to!, name: late.routeName } : item.to!;
  }

  return { countOf, countText, hasTodo, linkTo };
}
