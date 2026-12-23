import { RouterLinkStub, flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { AxiosError } from 'axios';
import { beforeEach, expect, it, vi } from 'vitest';
import { apiClient } from '@/api/request';
import type { FactoryWork } from '@/types/factoryWork';
import FactoryWorkDetail from './detail/index.vue';
import FactoryWorkList from './list/index.vue';

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock('vue-router', () => ({ useRouter: () => router, useRoute: () => ({ params: { id: 'task-1' } }) }));
vi.mock('@/api/request', () => ({ apiClient: { get: vi.fn(), post: vi.fn() } }));

const global = { plugins: [ElementPlus], stubs: { RouterLink: RouterLinkStub } };
const item: FactoryWork = {
  id: 'task-1',
  number: 'TASK-2026-001',
  task_number: 'HT-100',
  title: '跟进回货',
  description: '向加工厂确认进度',
  criteria: '核实实收数量',
  manager: '厂长',
  assignee: '员工甲',
  assignee_id: 'e-1',
  priority: 'HIGH',
  status: 'PENDING',
  due_at: '2026-12-17T08:00:00Z',
  overdue: true,
  version: 1,
  result: '',
  created_at: '2026-12-17T02:30:00Z',
  completed_at: null,
  submitted_at: null,
  blocker: '',
  can_feedback: true,
  events: []
};
const get = vi.mocked(apiClient.get);
const post = vi.mocked(apiClient.post);
const response = (fields: Partial<FactoryWork> = {}, etag = '"v1"') => ({
  data: { ...item, ...fields },
  headers: { etag }
});
const working = { status: 'IN_PROGRESS' } as const;
beforeEach(() => vi.resetAllMocks());

it('按生产任务单号搜索工作，点标题打开本人工作详情', async () => {
  get.mockResolvedValueOnce({ data: { items: [item, { ...item, task_number: 'HT-200', id: 'task-2' }] } });
  const list = mount(FactoryWorkList, { global });
  await flushPromises();
  expect(get).toHaveBeenCalledWith('/api/v1/factory-work/');
  await list.get('.search input').setValue(' ht-100 ');
  expect(list.findAll('tbody tr')).toHaveLength(1);
  expect(list.get('tbody td').text()).toBe('HT-100');
  expect(list.text()).toContain('2026-12-17 16:00:00');
  expect(list.text()).toContain('已逾期');
  expect(list.getComponent(RouterLinkStub).props('to')).toEqual({
    name: 'factory-work-detail',
    params: { id: 'task-1' }
  });
  list.unmount();
});

it('接单后才可反馈，提交结果用新版本且不能自行验收', async () => {
  get.mockResolvedValueOnce(response());
  post
    .mockResolvedValueOnce(response(working, '"v2"'))
    .mockResolvedValueOnce(response({ status: 'SUBMITTED', result: '实收50件', can_feedback: false }, '"v3"'));
  const page = mount(FactoryWorkDetail, { global });
  await flushPromises();
  expect(get).toHaveBeenCalledWith('/api/v1/factory-work/task-1/');
  expect(page.find('textarea').exists()).toBe(false);
  await page.get('[data-action=accept]').trigger('click');
  await flushPromises();
  expect(post).toHaveBeenCalledWith(
    '/api/v1/factory-work/task-1/feedback/',
    { action: 'accept', note: '' },
    { headers: { 'If-Match': '"v1"', 'Idempotency-Key': expect.any(String) } }
  );
  await page.get('textarea').setValue('  ');
  expect(page.get('.actions button').attributes('disabled')).toBeDefined();
  await page.get('textarea').setValue(' 实收50件 ');
  await page.get('[data-action=submit]').trigger('click');
  await flushPromises();
  expect(post).toHaveBeenLastCalledWith(
    '/api/v1/factory-work/task-1/feedback/',
    { action: 'submit', note: '实收50件' },
    { headers: { 'If-Match': '"v2"', 'Idempotency-Key': expect.any(String) } }
  );
  expect(page.text()).toContain('待厂长验收');
  expect(page.text()).toContain('实收50件');
  expect(page.find('[data-action=accept], .feedback').exists()).toBe(false);
  page.unmount();
});

it('本人发出的工作仅查看处理记录，不能代接单或代反馈', async () => {
  get.mockResolvedValueOnce(
    response({
      ...working,
      can_feedback: false,
      events: [{ action: 'progress', label: '反馈进度', actor: '员工甲', note: '已到仓，待清点', at: item.created_at }]
    })
  );
  const page = mount(FactoryWorkDetail, { global });
  await flushPromises();
  expect(page.text()).toContain('已到仓，待清点');
  expect(page.find('[data-action=accept], .feedback, textarea').exists()).toBe(false);
  expect(post).not.toHaveBeenCalled();
  page.unmount();
});

it('阻碍状态的反馈进度按钮说明会恢复，最新记录排在最前', async () => {
  get.mockResolvedValueOnce(
    response({
      status: 'BLOCKED',
      blocker: '缺料',
      events: [
        { action: 'accept', label: '员工接单', actor: '员工甲', at: item.created_at, note: '' },
        { action: 'blocked', label: '反馈阻碍', actor: '员工甲', at: item.due_at, note: '缺料' }
      ]
    })
  );
  post.mockResolvedValueOnce(response(working, '"v2"'));
  const page = mount(FactoryWorkDetail, { global });
  await flushPromises();
  expect(page.get('.history li').text()).toContain('缺料');
  expect(page.get('.actions button').text()).toContain('已恢复');
  await page.get('textarea').setValue('物料已补齐');
  await page.get('.actions button').trigger('click');
  await flushPromises();
  expect(post.mock.calls[0]?.[1]).toEqual({ action: 'progress', note: '物料已补齐' });
  expect(page.text()).toContain('进行中');
  page.unmount();
});

it('反馈阻碍遇网络异常沿用原键重试，版本冲突须刷新且保留草稿', async () => {
  get.mockResolvedValueOnce(response(working)).mockResolvedValueOnce(response(working, '"v2"'));
  post.mockRejectedValueOnce(new AxiosError('网络异常')).mockRejectedValueOnce(
    new AxiosError('旧版本', undefined, undefined, undefined, {
      status: 412,
      data: {},
      headers: {},
      config: {} as never,
      statusText: 'Precondition Failed'
    })
  );
  const page = mount(FactoryWorkDetail, { global });
  await flushPromises();
  await page.get('textarea').setValue('缺少材料');
  for (let i = 0; i < 2; i += 1) {
    await page.get('[data-action=blocked]').trigger('click');
    await flushPromises();
  }
  expect(post.mock.calls).toHaveLength(2);
  expect(post.mock.calls[0]).toEqual(post.mock.calls[1]);
  expect(post.mock.calls[0]?.[1]).toEqual({ action: 'blocked', note: '缺少材料' });
  expect(page.get('.actions button').attributes('disabled')).toBeDefined();
  await page.get('[data-action=refresh]').trigger('click');
  await flushPromises();
  expect(page.get('textarea').element.value).toBe('缺少材料');
  expect(page.get('.actions button').attributes('disabled')).toBeUndefined();
  page.unmount();
});
