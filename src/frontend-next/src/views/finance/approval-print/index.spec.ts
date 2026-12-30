import type { Component } from 'vue';
import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElDatePicker, ElSelect, ElTable } from 'element-plus';
import { AxiosError } from 'axios';
import type { AxiosResponse } from 'axios';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { apiClient } from '@/api/request';
import { printPdf } from '@/utils/print-pdf';
import type { ApprovalSlip } from '@/types/approvalPrint';
import { button, click, findButton, mountFinance } from '../shared/spec-support';
import ApprovalPrint from './index.vue';

const access = vi.hoisted(() => ({ permission: 'wecom.print_approval' }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    identityReady: true,
    user: { is_superuser: false, display_name: '测试财务' },
    hasPermission: (permission: string) => permission === access.permission
  })
}));
vi.mock('@/api/request', () => ({ apiClient: { get: vi.fn(), post: vi.fn() } }));
vi.mock('@/utils/print-pdf', () => ({ printPdf: vi.fn() }));

const slip = (id: string, more: Partial<ApprovalSlip> = {}): ApprovalSlip => ({
  id,
  type: '报销',
  applicant: '测试甲',
  department: '品质部',
  reason: '购买材料',
  amount: '1659.00',
  submitted_at: 1797004800 + Number(id),
  passed_at: 1797008400,
  printed_at: null,
  printed_by: '',
  ...more
});
const failure = (status: number, data: unknown) =>
  new AxiosError('失败', undefined, undefined, undefined, { status, data } as AxiosResponse);

let wrapper: VueWrapper;
const table = () => wrapper.findComponent(ElTable as Component);
const shown = () => (table().props() as { data: ApprovalSlip[] }).data.map(row => row.id);
async function choose(...ids: string[]) {
  const { data } = table().props() as { data: ApprovalSlip[] };
  const { toggleRowSelection } = table().vm as unknown as {
    toggleRowSelection: (row: ApprovalSlip, on: boolean) => void;
  };
  ids.forEach(id =>
    toggleRowSelection(
      data.find(row => row.id === id)!,
      true
    )
  );
  await flushPromises();
}
async function open() {
  ({ wrapper } = await mountFinance(ApprovalPrint));
}

beforeEach(() => {
  vi.useFakeTimers({ now: new Date('2026-12-30T04:00:00Z'), toFake: ['Date'] });
  access.permission = 'wecom.print_approval';
  vi.mocked(printPdf).mockReset();
  vi.mocked(apiClient.post).mockReset();
  vi.mocked(apiClient.get)
    .mockReset()
    .mockImplementation(async (_, options) =>
      (options!.params as { cursor: string }).cursor
        ? { data: { data: [slip('3', { type: '付款', applicant: '测试乙', amount: null })], next_cursor: '' } }
        : {
            data: {
              data: [slip('1'), slip('2', { printed_at: '2026-12-29T02:00:00Z', printed_by: '测试丙' })],
              next_cursor: 'n'
            }
          }
    );
});
afterEach(() => {
  wrapper.unmount();
  vi.useRealTimers();
});

it('打开就读最近七天的全部页，筛选默认都不勾', async () => {
  await open();
  expect(vi.mocked(apiClient.get).mock.calls.map(([, options]) => options!.params)).toEqual([
    { start: '2026-12-24', end: '2026-12-30', cursor: '' },
    { start: '2026-12-24', end: '2026-12-30', cursor: 'n' }
  ]);
  expect(shown()).toEqual(['3', '2', '1']);
  expect(wrapper.text()).toContain('1,659.00');
  expect(wrapper.text()).toContain('共 3 条');
  expect(button(wrapper, '打印（0）').attributes('disabled')).toBeDefined();
});

it('按表格的顺序打印勾选的，打完标成已打印', async () => {
  await open();
  vi.mocked(apiClient.post).mockResolvedValue({ data: new Blob(['%PDF']) });
  await choose('1', '3');
  await click(wrapper, '打印（2）');
  expect(vi.mocked(apiClient.post).mock.calls[0].slice(0, 2)).toEqual([
    '/api/v1/wecom/approvals/print/',
    { numbers: ['3', '1'] }
  ]);
  expect(printPdf).toHaveBeenCalledOnce();
  expect(wrapper.text()).not.toContain('未打印');
});

it('换了筛选要重新勾，不会把看不见的打出来', async () => {
  await open();
  vi.mocked(apiClient.post).mockResolvedValue({ data: new Blob(['%PDF']) });
  await choose('1', '3');
  wrapper.findAllComponents(ElSelect as Component)[0].vm.$emit('update:modelValue', '付款');
  await flushPromises();
  expect(shown()).toEqual(['3']);
  expect(button(wrapper, '打印（0）').attributes('disabled')).toBeDefined();
  await choose('3');
  await click(wrapper, '打印（1）');
  expect(vi.mocked(apiClient.post).mock.calls[0][1]).toEqual({ numbers: ['3'] });
});

it('能只看未打印的，筛不到时可以清除', async () => {
  await open();
  wrapper.findAllComponents(ElSelect as Component)[1].vm.$emit('update:modelValue', 'no');
  await flushPromises();
  expect(shown()).toEqual(['3', '1']);
  await wrapper.find('input[placeholder="审批编号、申请人、事由"]').setValue('没有这个人');
  expect(wrapper.text()).toContain('没有匹配的审批单');
  await click(wrapper, '清除筛选');
  expect(shown()).toEqual(['3', '2', '1']);
});

it('打印失败时说清是哪张，不标已打印', async () => {
  await open();
  const reason = '审批单 1 不是已通过的报销或付款，请重新查询后再选。';
  const body = JSON.stringify({ error: { message: reason } });
  // jsdom 的 Blob 没有 text()，浏览器都有，这里补上
  vi.mocked(apiClient.post).mockRejectedValue(
    failure(400, Object.assign(new Blob([body]), { text: async () => body }))
  );
  await choose('1');
  await click(wrapper, '打印（1）');
  expect(wrapper.text()).toContain(reason);
  expect(printPdf).not.toHaveBeenCalled();
  expect(wrapper.text()).toContain('未打印');
});

it('企业微信读不到时说明原因，可以重试；换日期会重新读', async () => {
  vi.mocked(apiClient.get).mockRejectedValueOnce(
    failure(502, { error: { message: '请管理员检查可调用接口的应用。' } })
  );
  await open();
  expect(wrapper.text()).toContain('请管理员检查可调用接口的应用。');
  await click(wrapper, '重新加载');
  expect(shown()).toHaveLength(3);
  wrapper.findComponent(ElDatePicker as Component).vm.$emit('update:modelValue', ['2026-12-01', '2026-12-05']);
  await flushPromises();
  expect(vi.mocked(apiClient.get).mock.lastCall![1]!.params).toMatchObject({ start: '2026-12-01', end: '2026-12-05' });
});

it('没有权限就不读', async () => {
  access.permission = 'finance.view_supplierpayment';
  await open();
  expect(wrapper.text()).toContain('无权打印审批单');
  expect(findButton(wrapper, '打印（0）')).toBeUndefined();
  expect(apiClient.get).not.toHaveBeenCalled();
});
