import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import {
  cancelOutboundMessage,
  fetchOutboundMessage,
  fetchOutboundMessages,
  fetchOutboundOptions
} from '@/api/outreach';
import { mountListPage } from '@/test/list-page';
import OutboundList from './index.vue';

const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: (name: string) => permissions.has(name) }) }));
vi.mock('@/api/outreach', async importOriginal => ({
  ...(await importOriginal<object>()),
  fetchOutboundMessages: vi.fn(),
  fetchOutboundOptions: vi.fn(),
  fetchOutboundMessage: vi.fn(),
  cancelOutboundMessage: vi.fn()
}));

const message = (id: string, status = 'QUEUED') => ({
  id,
  from_address: 'sales@example.test',
  from_name: 'Sales',
  to_address: `${id}@example.com`,
  subject: `主题 ${id}`,
  status,
  status_label: status,
  created_at: '2026-12-10T01:00:00Z',
  text_body: `正文 ${id}`,
  attempt_count: 0
});
let wrapper: VueWrapper;
const view = () => document.querySelector('.app-window-dialog')!;
const dialogButton = (text: string) =>
  [...view().querySelectorAll('button')].find(item => item.textContent?.trim() === text);
const openRow = async (index: number) => {
  await wrapper.findAll('[data-action="detail"]')[index].trigger('click');
  await flushPromises();
};

async function open(url = '/list') {
  wrapper = (await mountListPage(OutboundList, url, [])).wrapper;
}

beforeEach(() => {
  vi.clearAllMocks();
  permissions.clear();
  permissions.add('mailer.view_outboundmessage');
  vi.mocked(fetchOutboundOptions).mockResolvedValue({ statuses: [], owners: [] });
  vi.mocked(fetchOutboundMessages).mockResolvedValue({
    data: [message('a'), message('b')],
    meta: { total: 2, total_pages: 1 }
  } as never);
  vi.mocked(fetchOutboundMessage).mockImplementation(async id => ({ data: message(id), etag: `"${id}"` }) as never);
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
});

it('地址栏带来的筛选直接用于查询', async () => {
  await open('/list?status=FAILED&owner=o1');
  expect(vi.mocked(fetchOutboundMessages).mock.lastCall![0]).toMatchObject({ status: 'FAILED', owner: 'o1' });
});

it('取消发送：有权限、还在排队才有按钮，确认后带版本号提交', async () => {
  await open();
  await openRow(0);
  expect(dialogButton('取消发送')).toBeUndefined();
  wrapper.unmount();

  permissions.add('mailer.change_outboundmessage');
  const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
  await open();
  await openRow(0);
  dialogButton('取消发送')!.click();
  await flushPromises();
  expect(confirm.mock.calls[0][0]).toContain('取消发给 a@example.com 的这封信');
  expect(cancelOutboundMessage).not.toHaveBeenCalled();

  confirm.mockResolvedValue('confirm' as never);
  vi.mocked(cancelOutboundMessage).mockRejectedValueOnce(new Error('这封信已经开始发送'));
  dialogButton('取消发送')!.click();
  await flushPromises();
  expect(view().textContent).toContain('这封信已经开始发送');

  vi.mocked(cancelOutboundMessage).mockResolvedValueOnce({ data: message('a', 'CANCELLED'), etag: '"a2"' } as never);
  dialogButton('取消发送')!.click();
  await flushPromises();
  expect(cancelOutboundMessage).toHaveBeenLastCalledWith('a', '"a"');
  expect(dialogButton('取消发送')).toBeUndefined();
});

it('连续打开两封时只显示后打开的', async () => {
  let finishFirst: (value: never) => void = () => {};
  vi.mocked(fetchOutboundMessage).mockImplementationOnce(
    () =>
      new Promise(resolve => {
        finishFirst = resolve;
      })
  );
  await open();
  await openRow(0);
  await openRow(1);
  finishFirst({ data: message('a'), etag: '"a"' } as never);
  await flushPromises();
  expect(view().textContent).toContain('正文 b');
  expect(view().textContent).not.toContain('正文 a');
});
