import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessage, ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { createSuppression, fetchSuppressions } from '@/api/outreach';
import { button, mountListPage } from '@/test/list-page';
import SuppressionList from './index.vue';

const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: (name: string) => permissions.has(name) }) }));
vi.mock('@/api/outreach', async importOriginal => ({
  ...(await importOriginal<object>()),
  fetchSuppressions: vi.fn(),
  fetchSuppressionReasons: vi.fn(async () => []),
  createSuppression: vi.fn()
}));

let wrapper: VueWrapper;
const view = () => document.querySelector<HTMLElement>('.app-window-dialog')!;
const submit = async () => {
  [...view().querySelectorAll('button')].find(item => item.textContent?.trim() === '加入')!.click();
  await flushPromises();
};

async function open() {
  wrapper = (await mountListPage(SuppressionList, '/list', [])).wrapper;
}

beforeEach(() => {
  vi.clearAllMocks();
  permissions.clear();
  permissions.add('mailer.view_suppression').add('mailer.add_suppression');
  vi.mocked(fetchSuppressions).mockResolvedValue({
    data: [{ id: 'x1', email: '', domain: 'example.com', reason_label: '人工', detail: '', created_at: '' }],
    meta: { total: 1, total_pages: 1 }
  } as never);
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
});

it('只有新增权限能看到“加入名单”；名单不能改也不能删', async () => {
  permissions.delete('mailer.add_suppression');
  await open();
  expect(wrapper.text()).toContain('整个域名 @example.com');
  expect(wrapper.text()).not.toContain('加入名单');
  expect(wrapper.findAll('tbody button')).toHaveLength(0);
});

it('没填时提醒；失败原因留在窗口里；成功后关闭并重新读取', async () => {
  const warning = vi.spyOn(ElMessage, 'warning');
  const confirm = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
  await open();
  await button(wrapper, '加入名单').trigger('click');
  await submit();
  expect(confirm).not.toHaveBeenCalled();
  expect(warning).toHaveBeenCalledWith('请填写邮箱');
  expect(createSuppression).not.toHaveBeenCalled();

  const input = view().querySelector<HTMLInputElement>('input[data-testid="suppression-value"]')!;
  input.value = 'no-more@example.com';
  input.dispatchEvent(new Event('input'));
  vi.mocked(createSuppression).mockRejectedValueOnce(new Error('已经在名单里'));
  await submit();
  expect(view().textContent).toContain('已经在名单里');

  vi.mocked(createSuppression).mockResolvedValueOnce({} as never);
  await submit();
  expect(createSuppression).toHaveBeenLastCalledWith({ email: 'no-more@example.com', detail: '' });
  expect(fetchSuppressions).toHaveBeenCalledTimes(2);
});

it('加入前说清楚以后不给谁发，点“再看看”就不加', async () => {
  const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
  await open();
  await button(wrapper, '加入名单').trigger('click');
  view().querySelector<HTMLInputElement>('input[value="domain"]')!.click();
  await flushPromises();
  const input = view().querySelector<HTMLInputElement>('input[data-testid="suppression-value"]')!;
  input.value = '@example.com';
  input.dispatchEvent(new Event('input'));
  await submit();
  expect(confirm.mock.calls[0]?.[0]).toContain('所有 @example.com 结尾的邮箱');
  expect(createSuppression).not.toHaveBeenCalled();
  expect(input.value).toBe('@example.com');
});
