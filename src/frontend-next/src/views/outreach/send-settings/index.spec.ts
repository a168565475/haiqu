import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessage } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import {
  createSendingMailbox,
  fetchSendSettings,
  testMailboxSend,
  updateChangyou,
  updateSendSettings,
  updateSendingMailbox
} from '@/api/outreach';
import { mountListPage } from '@/test/list-page';
import SendSettings from './index.vue';
import { newMailbox, presetServers } from './mailbox-form';

const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: (name: string) => permissions.has(name) }) }));
vi.mock('@/api/outreach', async importOriginal => ({
  ...(await importOriginal<object>()),
  fetchSendSettings: vi.fn(),
  updateSendSettings: vi.fn(),
  updateSendingMailbox: vi.fn(),
  createSendingMailbox: vi.fn(),
  updateChangyou: vi.fn(),
  testMailboxSend: vi.fn()
}));

const settings = {
  daily_limit: 200,
  window_start_hour: 9,
  window_end_hour: 17,
  min_gap_seconds: 60,
  max_gap_seconds: 180,
  fallback_timezone: 'Europe/Berlin',
  mailbox_daily_cap: 50,
  imap_interval_minutes: 2,
  track_opens: false
};
const mailbox = {
  id: 'b1',
  email_address: 'sales@example.test',
  display_name: 'Sales',
  username: 'sales',
  smtp_host: 'smtp.example.test',
  smtp_port: 465,
  smtp_security: 'SSL',
  is_active: true,
  daily_limit: 40,
  sent_today: 3,
  version: '"m1"',
  use_for_sending: true,
  send_channel: 'SMTP',
  imap_enabled: false,
  imap_host: '',
  imap_port: 993,
  imap_security: 'SSL',
  imap_checked_at: null,
  imap_error_code: '',
  imap_error_detail: '',
  signature: '',
  paused_at: null,
  pause_reason: '',
  owner_name: ''
};
const pageData = (changes: object = {}) => ({
  data: {
    settings: { ...settings, updated_at: '2026-12-10T01:00:00Z' },
    today: { sent: 3, limit: 200, remaining: 197 },
    queued: 1,
    mailboxes: [mailbox],
    is_admin: false,
    changyou: null,
    stats: [],
    ...changes
  },
  etag: '"v1"'
});

let wrapper: VueWrapper;
const view = (title: string) => document.querySelector<HTMLElement>(`.app-window-dialog[aria-label^="${title}"]`)!;
const click = async (root: ParentNode, text: string) => {
  [...root.querySelectorAll('button')].find(item => item.textContent?.trim() === text)!.click();
  await flushPromises();
};
const fill = async (input: HTMLInputElement, value: string) => {
  input.value = value;
  input.dispatchEvent(new Event('input'));
  await flushPromises();
};

async function open(changes: object = {}) {
  vi.mocked(fetchSendSettings).mockResolvedValue(pageData(changes) as never);
  wrapper = (await mountListPage(SendSettings, '/list', [])).wrapper;
}

beforeEach(() => {
  vi.clearAllMocks();
  permissions.clear();
  for (const name of ['view_sendsettings', 'change_sendsettings', 'change_mailbox', 'add_mailbox']) {
    permissions.add(`mailer.${name}`);
  }
});
afterEach(() => {
  wrapper?.unmount();
  vi.restoreAllMocks();
});

it('没有修改权限时只读，也不能新增或设置邮箱', async () => {
  permissions.clear();
  permissions.add('mailer.view_sendsettings');
  await open();
  expect(wrapper.text()).toContain('9–17 点');
  expect(wrapper.find('[data-testid="rules-form"]').exists()).toBe(false);
  for (const text of ['保存', '新增邮箱', '设置']) {
    expect(
      wrapper.findAll('button').some(item => item.text() === text),
      text
    ).toBe(false);
  }
});

it('保存发送规则：时间不对不提交，正确时带版本号提交全部规则', async () => {
  const warning = vi.spyOn(ElMessage, 'warning');
  await open();
  const start = wrapper.find('input[aria-label="工作时间开始"]');
  await start.setValue('18');
  await wrapper.find('[data-testid="save-rules"]').trigger('click');
  expect(warning).toHaveBeenCalledWith('结束时间必须晚于开始时间');
  expect(updateSendSettings).not.toHaveBeenCalled();

  await start.setValue('8');
  vi.mocked(updateSendSettings).mockResolvedValue(pageData() as never);
  await wrapper.find('[data-testid="save-rules"]').trigger('click');
  await flushPromises();
  expect(updateSendSettings).toHaveBeenCalledWith({ ...settings, window_start_hour: 8 }, '"v1"');
});

it('邮箱设置：没换密码时不提交密码；换了密码保存后从页面清掉；失败原因留在窗口里', async () => {
  await open();
  await click(wrapper.element, '设置');
  const dialog = view('邮箱设置');
  const [name] = dialog.querySelectorAll('input');
  await fill(name, 'New name');
  vi.mocked(updateSendingMailbox).mockRejectedValueOnce(new Error('登录失败'));
  await click(dialog, '保存');
  expect(vi.mocked(updateSendingMailbox).mock.lastCall![1]).toMatchObject({ display_name: 'New name' });
  expect(vi.mocked(updateSendingMailbox).mock.lastCall![1]).not.toHaveProperty('password');
  expect(vi.mocked(updateSendingMailbox).mock.lastCall![2]).toBe('"m1"');
  expect(dialog.textContent).toContain('登录失败');

  const password = dialog.querySelector<HTMLInputElement>('input[type="password"]')!;
  await fill(password, 'test-only-value');
  vi.mocked(updateSendingMailbox).mockResolvedValueOnce(pageData() as never);
  await click(dialog, '保存');
  expect(vi.mocked(updateSendingMailbox).mock.lastCall![1]).toMatchObject({ password: 'test-only-value' });
  expect(password.value).toBe('');
});

it('改过设置没保存时不能测试发信', async () => {
  const warning = vi.spyOn(ElMessage, 'warning');
  await open();
  await click(wrapper.element, '设置');
  const dialog = view('邮箱设置');
  await fill(dialog.querySelectorAll('input')[0], 'New name');
  await click(dialog, '测试发信');
  expect(warning).toHaveBeenCalledWith('请先保存设置，再测试发信');
  expect(testMailboxSend).not.toHaveBeenCalled();
});

it('新增邮箱缺必填项时不提交', async () => {
  const warning = vi.spyOn(ElMessage, 'warning');
  await open();
  await click(wrapper.element, '新增邮箱');
  await click(view('新增邮箱'), '添加');
  expect(warning).toHaveBeenCalledWith('邮箱地址、发件人名字、密码或授权码、发信服务器都要填');
  expect(createSendingMailbox).not.toHaveBeenCalled();
});

it('常见邮箱带出服务器，已经填过的不改', () => {
  const form = { ...newMailbox(), email_address: 'someone@163.com', imap_host: 'imap.custom.test' };
  expect(presetServers(form)).toEqual({ smtp_host: 'smtp.163.com', smtp_port: 465, smtp_security: 'SSL' });
});

it('畅邮 Token Key 只显示末几位，没重填时不提交', async () => {
  const changyou = {
    user_id: 'u1',
    key_hint: 'ab12',
    configured: true,
    from_mailbox: false,
    summary: null,
    checked_at: null,
    check_error: '',
    callback_urls: []
  };
  await open({ is_admin: true, changyou });
  const key = wrapper.find<HTMLInputElement>('input[type="password"]');
  expect(key.element.value).toBe('');
  expect(key.element.placeholder).toBe('已保存 ····ab12');
  vi.mocked(updateChangyou).mockResolvedValue(pageData({ is_admin: true, changyou }) as never);
  await wrapper.find('[data-testid="save-changyou"]').trigger('click');
  await flushPromises();
  expect(updateChangyou).toHaveBeenCalledWith({ user_id: 'u1', from_mailbox: false });
});
