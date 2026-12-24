import { useRouter } from 'vue-router';
import type { LocationQueryRaw, RouteLocationRaw } from 'vue-router';
import type { MenuItem } from '@/config/sidebarMenu';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import { createPageTab } from '@/utils/pageTabs';
import { usePageTabsStore } from '@/stores/pageTabs';
import { planTabs } from '@/views/workshop/plan-list/plan-config';

/**
 * 菜单上有数字时，点进去就筛好这些单，条数和数字一样。
 * 没列在这里的：开发信审核、品质检验打开就是待办；采购需求、委外加工要办的还没有单，由页面顶上的提示列出。
 */
const todoQueries: Record<string, LocationQueryRaw> = {
  'purchase-inbounds': { status: 'WAITING_RECEIPT' },
  'warehouse-outsourcing': { waiting: '1' },
  'material-issues': { status: 'PENDING_REVIEW' },
  'semi-receipt-records': { pending: '1' },
  'purchase-tracking': { risk: 'OVERDUE' },
  'workshop-internal-plan': { late: '1' }
};

export function useMenuTodos() {
  const router = useRouter();
  const store = useMenuTodoStore();
  const tabs = usePageTabsStore();

  const countOf = (item: MenuItem) => store.counts[item.key] ?? 0;
  const countText = (item: MenuItem) => (countOf(item) > 99 ? '99+' : String(countOf(item)));
  const hasTodo = (module: MenuItem) => (module.children ?? [module]).some(item => countOf(item) > 0);

  /** 作业计划一个菜单管四张计划，直接打开有逾期的那张 */
  function pageOf(item: MenuItem) {
    const late = item.key === 'workshop-internal-plan' && planTabs.find(tab => store.plans[tab.category]);
    return late ? { ...item.to!, name: late.routeName } : item.to!;
  }

  /** 页面已经开着就回到原来的样子，不动别人填的筛选条件 */
  function linkTo(item: MenuItem): RouteLocationRaw {
    const query = todoQueries[item.key];
    if (!query || !countOf(item)) return item.to!;
    const page = pageOf(item);
    const id = createPageTab(router.resolve(page))?.id;
    return tabs.tabs.some(tab => tab.id === id) ? page : { ...page, query };
  }

  return { countOf, countText, hasTodo, linkTo };
}
