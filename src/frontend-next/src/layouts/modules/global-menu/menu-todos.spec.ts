import { mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { RouteRecordRaw } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { sidebarMenuItems } from '@/config/sidebarMenu';
import type { MenuItem } from '@/config/sidebarMenu';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import { usePageTabsStore } from '@/stores/pageTabs';
import { groupSections } from '../../use-erp-menu';
import MenuLinks from './menu-links.vue';
import TodoDot from './todo-dot.vue';

vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: null }) }));

const moduleOf = (key: string) => sidebarMenuItems.find(item => item.key === key)!;
const page = { template: '<i />' };
const names = sidebarMenuItems.flatMap(item => (item.children ?? [item]).flatMap(child => child.to?.name ?? []));
const routes = [...new Set([...names, 'workshop-assembly-plan'])].map((name): RouteRecordRaw => ({
  path: `/${name}`,
  name,
  component: page,
  meta: { layout: 'erp', breadcrumbs: [{ label: name }] }
}));

function links(module: MenuItem) {
  const router = createRouter({ history: createMemoryHistory(), routes });
  const wrapper = mount(MenuLinks, {
    props: { sections: groupSections(module.children), activeItemKey: '' },
    global: { plugins: [router] }
  });
  const find = (label: string) => wrapper.findAll('a').find(link => link.text().startsWith(label))!;
  return { find, router };
}

describe('菜单角标', () => {
  beforeEach(() => {
    sessionStorage.clear();
    setActivePinia(createPinia());
  });

  it('有要办的才显示数字，超过 99 显示 99+，点进去就筛好', () => {
    useMenuTodoStore().counts = { 'purchase-inbounds': 2, 'warehouse-outsourcing': 120, 'material-issues': 0 };
    const { find } = links(moduleOf('warehouse-management'));
    expect(find('采购入库').get('.menu-link__count').text()).toBe('2');
    expect(find('采购入库').attributes('href')).toBe('/purchase-inbounds?status=WAITING_RECEIPT');
    expect(find('委外管理').get('.menu-link__count').text()).toBe('99+');
    expect(find('车间领料').find('.menu-link__count').exists()).toBe(false);
    expect(find('车间领料').attributes('href')).toBe('/material-issues');
  });

  it('页面已经开着时不带筛选，保留填好的查询', () => {
    useMenuTodoStore().counts = { 'purchase-inbounds': 2 };
    const { router } = links(moduleOf('warehouse-management'));
    const tabs = usePageTabsStore();
    tabs.accountId = '1';
    tabs.recordRoute(router.resolve('/purchase-inbounds'));
    expect(links(moduleOf('warehouse-management')).find('采购入库').attributes('href')).toBe('/purchase-inbounds');
  });

  it('作业计划直接打开有逾期的那张计划', () => {
    const store = useMenuTodoStore();
    store.counts = { 'workshop-internal-plan': 12 };
    store.plans = { METAL: 0, ASSEMBLY: 12 };
    const { find } = links(moduleOf('workshop-management'));
    expect(find('作业计划').attributes('href')).toBe('/workshop-assembly-plan?late=1');
  });

  it('一级菜单里任意一页有要办的就亮红点', () => {
    const dot = (key: string) => {
      const router = createRouter({ history: createMemoryHistory(), routes });
      return mount(TodoDot, { props: { module: moduleOf(key) }, global: { plugins: [router] } }).find('.todo-dot');
    };
    useMenuTodoStore().counts = { 'purchase-inbounds': 2, 'purchase-orders': 0 };
    expect(dot('warehouse-management').exists()).toBe(true);
    expect(dot('procurement-management').exists()).toBe(false);
  });
});
