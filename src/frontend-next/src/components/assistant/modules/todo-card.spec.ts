import { defineComponent } from 'vue';
import { mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { sidebarMenuItems } from '@/config/sidebarMenu';
import { router } from '@/router';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import { useMenuTodos } from '@/layouts/use-menu-todos';
import type { AssistantTodoGroup } from '@/types/assistant';
import TodoCard from './todo-card.vue';

const openPage = vi.hoisted(() => vi.fn());
vi.mock('../use-page-opener', () => ({ usePageOpener: () => openPage }));

const group = (values: Partial<AssistantTodoGroup> = {}): AssistantTodoGroup => ({
  label: '等我验收的工作',
  count: 2,
  path: '/factory-work',
  rows: [
    { number: '', title: '盘点 A 区圆管', note: '吴示例 交的', path: '/factory-work/w1' },
    { number: '', title: '核对下周要交的单', note: '冯示例 交的', path: '' }
  ],
  hint: '说“这几项都验收通过”可以一起验收。',
  ...values
});
const open = (groups: AssistantTodoGroup[]) =>
  mount(TodoCard, { props: { groups }, global: { plugins: [ElementPlus] } });

/** 后端 todos.py 里“去办”的地址，和 tests/test_todos.py 的那份一致；键是菜单角标的名字 */
const badgePaths: Record<string, string> = {
  'purchase-orders': '/purchase-orders',
  'purchase-tracking': '/purchase-tracking?risk=OVERDUE',
  'purchase-inbounds': '/purchase-inbound?status=WAITING_RECEIPT',
  'purchase-receipt-records': '/purchase-inbound/records',
  'warehouse-outsourcing': '/warehouse/outsourcing?waiting=1',
  'material-issues': '/workshop/material-issues?status=PENDING_REVIEW',
  'semi-receipt-records': '/inventory/semi-finished/receipts?pending=1',
  'workshop-outsourcing': '/workshop/outsourcing',
  'outreach-sequences': '/outreach/sequences'
};

describe('待办卡', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    sessionStorage.clear();
    setActivePinia(createPinia());
  });

  it('列出几件、是哪几张、怎么接着说；只有带路，没有勾选和确认', async () => {
    const wrapper = open([group(), group({ label: '待审批的工价方案', count: 3, rows: [], hint: '' })]);
    expect(wrapper.text()).toContain('盘点 A 区圆管');
    expect(wrapper.text()).toContain('说“这几项都验收通过”可以一起验收。');
    expect(wrapper.find('input').exists()).toBe(false);
    expect(wrapper.findAll('button').map(button => button.text())).toEqual(['去办', '盘点 A 区圆管', '去办']);
    await wrapper.get('button[aria-label="去办 等我验收的工作"]').trigger('click');
    expect(openPage).toHaveBeenLastCalledWith('/factory-work', undefined);
    await wrapper.findAll('button')[1].trigger('click');
    expect(openPage).toHaveBeenLastCalledWith('/factory-work/w1');
  });

  it('有操作引导的，点“去办”打开页面后接着带', async () => {
    const guide = { name: '新建车缝外发单', key: 'sewing-order', keyword: '' };
    const wrapper = open([group({ path: '/workshop/outsourcing', guide })]);
    await wrapper.get('button[aria-label="去办 等我验收的工作"]').trigger('click');
    expect(openPage).toHaveBeenLastCalledWith('/workshop/outsourcing', guide);
  });

  it('别人的待办写明是谁的，只看，没有“去办”', () => {
    const rows = [{ number: 'HT90001', title: '折叠椅', note: '', path: '/production/tasks/1' }];
    const wrapper = mount(TodoCard, {
      props: { groups: [group({ path: '', count: 3, rows, hint: '' })], whose: '仓管 吴示例' },
      global: { plugins: [ElementPlus] }
    });
    expect(wrapper.text()).toContain('仓管 吴示例的待办');
    expect(wrapper.findAll('button').map(button => button.text())).toEqual(['HT90001']);
    expect(wrapper.text()).toContain('还有 2 件');
    expect(wrapper.text()).not.toContain('去办');
  });

  it('挂了生产任务单的点单号打开；没挂的点内容打开，内容不重复写', () => {
    const rows = [
      { number: 'HT90001', title: '折叠椅', note: '12-20 该收回，示例喷塑厂', path: '/warehouse/outsourcing/tube/t1' },
      { number: '', title: '盘点 A 区圆管', note: '', path: '/factory-work/w1' }
    ];
    const wrapper = open([group({ rows })]);
    expect(wrapper.findAll('li').map(item => item.text().replace(/\s+/g, ' '))).toEqual([
      'HT90001 折叠椅 12-20 该收回，示例喷塑厂',
      '盘点 A 区圆管'
    ]);
    expect(wrapper.findAll('li button').map(button => button.text())).toEqual(['HT90001', '盘点 A 区圆管']);
  });

  it('没列全的写明还有几件；内容不经手的不写“还有”', () => {
    expect(open([group({ count: 30 })]).text()).toContain('还有 28 件');
    expect(open([group({ count: 3, rows: [] })]).text()).not.toContain('还有');
  });

  it('“去办”和菜单角标打开同一个页面；菜单不加筛选', () => {
    const items = sidebarMenuItems.flatMap(item => item.children ?? [item]);
    const store = useMenuTodoStore();
    store.counts = Object.fromEntries([...Object.keys(badgePaths), 'workshop-internal-plan'].map(key => [key, 1]));
    const links: Record<string, string> = {};
    const linkOf = (key: string) => {
      const probe = defineComponent({
        setup() {
          links[key] = router.resolve(useMenuTodos().linkTo(items.find(item => item.key === key)!)).fullPath;
          return () => null;
        }
      });
      mount(probe, { global: { plugins: [router] } });
      return links[key];
    };
    for (const [key, path] of Object.entries(badgePaths)) expect(linkOf(key), key).toBe(path.split('?')[0]);
    const plans = { METAL: 'metalworking', CUTTING: 'cutting', SEWING: 'sewing', ASSEMBLY: 'assembly' } as const;
    for (const [category, page] of Object.entries(plans)) {
      store.plans = { [category]: 1 };
      expect(linkOf('workshop-internal-plan')).toBe(`/workshop/plans/${page}`);
    }
    for (const path of [
      '/factory-work',
      '/workshop/scheduling/new',
      '/workshop/wage-schemes?status=TO_APPROVE',
      '/business-purchasing/orders',
      '/business-purchasing/payments'
    ]) {
      expect(router.resolve(path).matched.length, path).toBeGreaterThan(0);
    }
  });
});
