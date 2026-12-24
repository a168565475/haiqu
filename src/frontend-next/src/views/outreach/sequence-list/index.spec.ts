import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { fetchSequenceResults, fetchSequences } from '@/api/outreach';
import { mountListPage } from '@/test/list-page';
import SequenceList from './index.vue';

const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: (name: string) => permissions.has(name) }) }));
vi.mock('@/api/outreach', async importOriginal => ({
  ...(await importOriginal<object>()),
  fetchSequences: vi.fn(),
  fetchSequenceResults: vi.fn(async () => [])
}));

const row = {
  id: 's1',
  company_name: '样例公司',
  contact_name: 'Anna',
  to_email: 'anna@example.com',
  language_code: 'en',
  status: 'PENDING_REVIEW',
  status_label: '待审核',
  stop_reason: '',
  owner_name: '',
  variant: 'STANDARD',
  needs_attention: true,
  created_at: '2026-12-10T01:00:00Z'
};
let wrapper: VueWrapper;

async function open(url = '/list') {
  const page = await mountListPage(SequenceList, url, ['outreach-sequence-review']);
  wrapper = page.wrapper;
  return page;
}

beforeEach(() => {
  vi.clearAllMocks();
  permissions.clear();
  permissions.add('outreach.view_sequence');
  vi.mocked(fetchSequences).mockResolvedValue({ data: [row], meta: { total: 1, total_pages: 1 } } as never);
});
afterEach(() => wrapper.unmount());

it('默认看待审核；切到“全部”时不限状态，刷新后仍是全部', async () => {
  const { router } = await open();
  expect(vi.mocked(fetchSequences).mock.lastCall![0]).toMatchObject({ status: 'PENDING_REVIEW', page: 1 });
  await wrapper.find('input[type="radio"][value="ALL"]').setValue(true);
  await flushPromises();
  expect(vi.mocked(fetchSequences).mock.lastCall![0]).toMatchObject({ status: '' });
  const url = router.currentRoute.value.fullPath;
  wrapper.unmount();
  await open(url);
  expect(vi.mocked(fetchSequences).mock.lastCall![0]).toMatchObject({ status: '' });
});

it('有审核权限时显示“审核”，点击整行进入审核页', async () => {
  await open();
  expect(wrapper.find('[data-action="open"]').text()).toBe('查看');
  wrapper.unmount();
  permissions.add('outreach.change_sequence');
  const { router } = await open();
  expect(wrapper.find('[data-action="open"]').text()).toBe('审核');
  await wrapper.find('tbody tr').trigger('click');
  await flushPromises();
  expect(router.currentRoute.value.name).toBe('outreach-sequence-review');
});

it('没有权限时不读取', async () => {
  permissions.clear();
  await open();
  expect(fetchSequences).not.toHaveBeenCalled();
  expect(wrapper.text()).toContain('当前账号无权查看开发信');
});

it('分得出超级开发信，顶上分两种看结果，统计读不到也不影响', async () => {
  vi.mocked(fetchSequences).mockResolvedValue({
    data: [{ ...row, kind: 'SUPER', kind_label: '超级开发信', variant: '' }],
    meta: { total: 1, total_pages: 1 }
  } as never);
  vi.mocked(fetchSequenceResults).mockResolvedValueOnce([
    { kind: 'STANDARD', label: '标准开发信', sent: 9, replied: 1, interested: 0 },
    { kind: 'SUPER', label: '超级开发信', sent: 2, replied: 1, interested: 1 }
  ]);
  await open('/list?kind=SUPER');
  expect(vi.mocked(fetchSequences).mock.lastCall![0]).toMatchObject({ kind: 'SUPER' });
  expect(wrapper.find('tbody').text()).toContain('超级开发信');
  const lines = wrapper.findAll('[data-testid="letter-result"]').map(item => item.text());
  expect(lines[1]).toBe('超级开发信：发成 2 家，回信 1，有兴趣 1');
  wrapper.unmount();
  vi.mocked(fetchSequenceResults).mockRejectedValueOnce(new Error('读不到'));
  await open();
  expect(wrapper.find('tbody').text()).toContain('样例公司');
});
