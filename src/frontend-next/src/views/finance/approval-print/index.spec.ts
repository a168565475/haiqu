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
  attachments: 2,
  submitted_at: 1797004800 + Number(id),
  status: '已通过',
  printable: true,
  passed_at: 1797008400,
  printed_at: null,
  printed_by: '',
  ...more
});
const failure = (status: number, data: unknown) =>
  new AxiosError('失败', undefined, undefined, undefined, { status, data } as AxiosResponse);

let wrapper: VueWrapper;
let stored: ApprovalSlip[];
let latest: ApprovalSlip[];
let sync: () => Promise<ApprovalSlip[]>;
let printing: () => Promise<Blob>;
const prints = () =>
  vi
    .mocked(apiClient.post)
    .mock.calls.filter(([url]) => url.endsWith('print/'))
    .map(call => call[1]);
const syncs = () =>
  vi
    .mocked(apiClient.post)
    .mock.calls.filter(([url]) => !url.endsWith('print/'))
    .map(call => call[1]);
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
  latest = [
    slip('3', { type: '付款', applicant: '测试乙', amount: null }),
    slip('2', { printed_at: '2026-12-29T02:00:00Z', printed_by: '测试丙' }),
    slip('1')
  ];
  stored = latest;
  printing = async () => new Blob(['%PDF']);
  vi.mocked(apiClient.get)
    .mockReset()
    .mockImplementation(async () => ({ data: { data: stored } }));
  vi.mocked(apiClient.post)
    .mockReset()
    .mockImplementation(async url => ({ data: url.endsWith('print/') ? await printing() : { data: await sync() } }));
  sync = async () => latest;
});
afterEach(() => {
  wrapper.unmount();
  vi.useRealTimers();
});

it('先显示存着的，再补上新的，筛选默认都不勾', async () => {
  stored = latest.slice(1);
  let finish = () => {};
  sync = () =>
    new Promise(resolve => {
      finish = () => resolve(latest);
    });
  await open();
  expect(vi.mocked(apiClient.get).mock.calls[0][1]!.params).toEqual({ start: '2026-12-24', end: '2026-12-30' });
  expect(syncs()).toEqual([{ start: '2026-12-24', end: '2026-12-30' }]);
  expect(shown()).toEqual(['2', '1']);
  expect(wrapper.text()).toContain('正在更新…');
  finish();
  await flushPromises();
  expect(shown()).toEqual(['3', '2', '1']);
  expect(wrapper.text()).not.toContain('正在更新…');
  expect(wrapper.text()).toContain('1,659.00');
  expect(button(wrapper, '打印（0）').attributes('disabled')).toBeDefined();
});

it('更新时没有变化，刚勾的不会掉', async () => {
  let finish = () => {};
  sync = () =>
    new Promise(resolve => {
      finish = () => resolve(latest.map(row => ({ ...row })));
    });
  await open();
  await choose('1');
  finish();
  await flushPromises();
  expect(button(wrapper, '打印（1）').attributes('disabled')).toBeUndefined();
});

it('看得到审批状态，没通过的勾不了，也能按状态筛', async () => {
  latest = [slip('2', { status: '审批中', printable: false, passed_at: null }), slip('1')];
  stored = latest;
  await open();
  expect(wrapper.text()).toContain('审批中');
  const boxes = wrapper.findAll('.el-table__body input[type="checkbox"]');
  expect(boxes.map(box => box.attributes('disabled') !== undefined)).toEqual([true, false]);
  wrapper.findAllComponents(ElSelect as Component)[1].vm.$emit('update:modelValue', '审批中');
  await flushPromises();
  expect(shown()).toEqual(['2']);
});

it('按表格的顺序打印勾选的，打完标成已打印', async () => {
  await open();
  await choose('1', '3');
  await click(wrapper, '打印（2）');
  expect(prints()).toEqual([{ numbers: ['3', '1'], attachments: false }]);
  expect(printPdf).toHaveBeenCalledOnce();
  expect(wrapper.text()).not.toContain('未打印');
});

it('附件默认不带，勾上才带；带附件一次最多 30 张', async () => {
  latest = Array.from({ length: 31 }, (_, index) => slip(String(31 - index)));
  stored = latest;
  await open();
  await choose('1');
  await wrapper.find('.el-checkbox:not(.el-table *) input[type="checkbox"]').setValue(true);
  await click(wrapper, '打印（1）');
  expect(prints()).toEqual([{ numbers: ['1'], attachments: true }]);
  await choose(...latest.map(row => row.id));
  expect(button(wrapper, '打印（31）').attributes('title')).toBe('一次最多打印 30 张');
  expect(button(wrapper, '打印（31）').attributes('disabled')).toBeDefined();
});

it('换了筛选要重新勾，不会把看不见的打出来', async () => {
  await open();
  await choose('1', '3');
  wrapper.findAllComponents(ElSelect as Component)[0].vm.$emit('update:modelValue', '付款');
  await flushPromises();
  expect(shown()).toEqual(['3']);
  expect(button(wrapper, '打印（0）').attributes('disabled')).toBeDefined();
  await choose('3');
  await click(wrapper, '打印（1）');
  expect(prints()).toEqual([{ numbers: ['3'], attachments: false }]);
});

it('能只看未打印的，筛不到时可以清除', async () => {
  await open();
  wrapper.findAllComponents(ElSelect as Component)[2].vm.$emit('update:modelValue', 'no');
  await flushPromises();
  expect(shown()).toEqual(['3', '1']);
  await wrapper.find('input[placeholder="审批编号、申请人、事由"]').setValue('没有这个人');
  expect(wrapper.text()).toContain('没有匹配的审批单');
  await click(wrapper, '清除筛选');
  expect(shown()).toEqual(['3', '2', '1']);
});

it('打印失败时说清是哪张，不标已打印', async () => {
  await open();
  const reason = '审批单 1 不是已通过的，请重新查询后再选。';
  const body = JSON.stringify({ error: { message: reason } });
  // jsdom 的 Blob 没有 text()，浏览器都有，这里补上
  printing = async () => {
    throw failure(400, Object.assign(new Blob([body]), { text: async () => body }));
  };
  await choose('1');
  await click(wrapper, '打印（1）');
  expect(wrapper.text()).toContain(reason);
  expect(printPdf).not.toHaveBeenCalled();
  expect(wrapper.text()).toContain('未打印');
});

it('企业微信读不到时，存着的照样能看能打，并说明原因', async () => {
  sync = async () => {
    throw failure(502, { error: { message: '请管理员检查可调用接口的应用。' } });
  };
  await open();
  expect(shown()).toHaveLength(3);
  expect(wrapper.text()).toContain('没有更新成，显示的是上次存下来的。请管理员检查可调用接口的应用。');
  sync = async () => latest;
  await click(wrapper, '重新更新');
  expect(wrapper.text()).not.toContain('没有更新成');
});

it('一张都没存又读不到时，可以重新加载；换日期会重新读', async () => {
  stored = [];
  sync = async () => {
    throw failure(502, { error: { message: '请过一分钟再试。' } });
  };
  await open();
  expect(wrapper.text()).toContain('请过一分钟再试。');
  sync = async () => latest;
  await click(wrapper, '重新加载');
  expect(shown()).toHaveLength(3);
  wrapper.findComponent(ElDatePicker as Component).vm.$emit('update:modelValue', ['2026-12-01', '2026-12-05']);
  await flushPromises();
  expect(syncs().at(-1)).toEqual({ start: '2026-12-01', end: '2026-12-05' });
});

it('导出页面上筛出来的，不管勾没勾', async () => {
  const saved: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function save(this: HTMLAnchorElement) {
    saved.push(this.download);
  });
  URL.createObjectURL = () => 'blob:test';
  URL.revokeObjectURL = () => {};
  await open();
  wrapper.findAllComponents(ElSelect as Component)[0].vm.$emit('update:modelValue', '报销');
  await flushPromises();
  await click(wrapper, '导出 Excel');
  expect(vi.mocked(apiClient.post).mock.lastCall!.slice(0, 2)).toEqual([
    '/api/v1/wecom/approvals/export/',
    { start: '2026-12-24', end: '2026-12-30', numbers: ['2', '1'] }
  ]);
  expect(saved).toEqual(['审批单_2026-12-24_2026-12-30.xlsx']);
  vi.restoreAllMocks();
});

it('没有权限就不读', async () => {
  access.permission = 'finance.view_supplierpayment';
  await open();
  expect(wrapper.text()).toContain('无权打印审批单');
  expect(findButton(wrapper, '打印（0）')).toBeUndefined();
  expect(apiClient.get).not.toHaveBeenCalled();
  expect(apiClient.post).not.toHaveBeenCalled();
});
