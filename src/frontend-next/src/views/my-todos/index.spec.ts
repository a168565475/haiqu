import { reactive } from 'vue';
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchMyTodoNumbers, fetchMyTodos } from '@/api/myTodos';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import MyTodosLink from '@/layouts/modules/global-header/my-todos-link.vue';
import type { MyTodoGroup } from '@/types/myTodos';
import MyTodos from './index.vue';

const auth = reactive({ user: { id: 1 } as object | null, identityGeneration: 0, identitySignature: 'a' });
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/api/myTodos');
vi.mock('@/api/menuTodos');
const numbers = vi.mocked(fetchMyTodoNumbers);
const page = vi.mocked(fetchMyTodos);

const group = (values: Partial<MyTodoGroup> = {}): MyTodoGroup => ({
  label: '等着排产的任务',
  count: 3,
  path: '/workshop/scheduling/new',
  late: false,
  rows: [
    { number: 'HT90001', title: '折叠椅', note: '交期 2026-12-31', path: '/production-tasks/1' },
    { number: '', title: '盘点 A 区圆管', note: '吴示例 派的', path: '/factory-work/w1' }
  ],
  ...values
});

async function open(component: object) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/my-todos', name: 'my-todos', component: { template: '<div />' } },
      { path: '/:rest(.*)*', component: { template: '<div />' } }
    ]
  });
  await router.push('/');
  const wrapper = mount(component, { global: { plugins: [router, ElementPlus] } });
  await flushPromises();
  return wrapper;
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.resetAllMocks();
  auth.identityGeneration = 0;
  setActivePinia(createPinia());
});
enableAutoUnmount(afterEach);
afterEach(() => vi.useRealTimers());

describe('右上角的我的待办', () => {
  const start = async () => {
    numbers.mockResolvedValue([
      { label: '待收货的采购', path: '/a', badge: ['counts', 'purchase-inbounds'] },
      { label: '等我批的付款', path: '/b', count: 2 },
      { label: '逾期没到的采购', path: '/c', badge: ['counts', 'purchase-tracking'], late: true }
    ]);
    const menu = useMenuTodoStore();
    menu.counts = { 'purchase-inbounds': 4, 'purchase-tracking': 164 };
    return { menu, wrapper: await open(MyTodosLink) };
  };

  it('只数轮到他办的，逾期的不算；超过 99 写 99+，没有就不放数字', async () => {
    const { menu, wrapper } = await start();
    expect(wrapper.get('.count').text()).toBe('6');
    expect(wrapper.get('a').attributes()).toMatchObject({ href: '/my-todos', 'aria-label': '我的待办，6 件' });
    menu.counts = { 'purchase-inbounds': 120 };
    await flushPromises();
    expect(wrapper.get('.count').text()).toBe('99+');
    numbers.mockResolvedValue([]);
    menu.changes += 1;
    await flushPromises();
    expect(wrapper.find('.count').exists()).toBe(false);
  });

  it('角标隔一阵重新读过，跟着重新取；换了账号先清掉', async () => {
    const { menu, wrapper } = await start();
    menu.counts = { ...menu.counts };
    await flushPromises();
    expect(numbers).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(61_000);
    menu.counts = { ...menu.counts };
    await flushPromises();
    expect(numbers).toHaveBeenCalledTimes(2);
    numbers.mockReturnValue(new Promise(() => {}));
    auth.identityGeneration += 1;
    await flushPromises();
    expect(wrapper.find('.count').exists()).toBe(false);
  });
});

describe('我的待办页', () => {
  it('分成等我办和已经逾期；一行一条，点开是那一张，没列全的写还有几件', async () => {
    page.mockResolvedValue({
      groups: [group(), group({ label: '逾期的车缝作业计划', path: '/workshop/plans/sewing', late: true, count: 2 })],
      failed: []
    });
    const wrapper = await open(MyTodos);
    expect(wrapper.findAll('h1').map(title => title.text())).toEqual(['等我办', '已经逾期']);
    const [first, second] = wrapper.findAll('ul');
    expect(first.findAll('a').map(link => [link.text(), link.attributes('href')])).toEqual([
      ['HT90001', '/production-tasks/1'],
      ['盘点 A 区圆管', '/factory-work/w1']
    ]);
    expect(first.text()).toContain('还有 1 件');
    expect(second.text()).not.toContain('还有');
    expect(wrapper.get('[aria-label="去办 等着排产的任务"]').attributes('href')).toBe('/workshop/scheduling/new');
  });

  it('没有要办的说一声；有几类没算出来的，不说没有', async () => {
    page.mockResolvedValue({ groups: [], failed: [] });
    expect((await open(MyTodos)).text()).toContain('现在没有等着你办的事');
    page.mockResolvedValue({ groups: [], failed: ['待收货的采购'] });
    const wrapper = await open(MyTodos);
    expect(wrapper.text()).toContain('这几类没有算出来：待收货的采购');
    expect(wrapper.text()).not.toContain('现在没有');
  });
});
