import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia, disposePinia, setActivePinia } from 'pinia';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/assistant';
import * as inbox from '@/api/notifications';
import { useAssistantStore } from '@/store/modules/assistant';
import { useAssistantMessagesStore } from '@/store/modules/assistant-messages';
import { useAuthStore } from '@/stores/auth';
import { useNotificationsStore } from '@/stores/notifications';
import type { AssistantMessage } from '@/types/assistant';
import type { NotificationItem } from '@/types/notifications';
import { message } from '@/components/assistant/message-fixture';
import DesktopBridge from './desktop-bridge.vue';

vi.mock('@/api/assistant');
vi.mock('@/api/myTodos', () => ({ fetchMyTodoNumbers: async () => [] }));
vi.mock('@/api/notifications');

const now = Date.parse('2026-12-01T01:00:00Z');
const read = vi.mocked(api.fetchNewMessages);
const unread = vi.mocked(inbox.getNotificationUnreadCount);
const page = vi.mocked(inbox.getNotificationInbox);
const notify = vi.fn();
const robot = vi.fn();
let tick: () => void;
let click: (key: string) => void;
let openRobot: () => void;
let dispose: () => void;

function login(id: number, testing = false) {
  useAuthStore().applyAuthResponse({
    authenticated: true,
    user: {
      id,
      display_name: '示例',
      username: 'example',
      is_superuser: false,
      employee: null,
      permissions: [],
      data_scope: ''
    },
    account_switch: { active: testing, can_return: testing, identity_version: 'v1' }
  });
}

function status(enabled = true, testing = false) {
  const assistant = useAssistantStore();
  assistant.status = {
    can_use: true,
    can_manage: false,
    enabled,
    testing,
    remembers: false,
    reads_files: false,
    reads_originals: false,
    runs_tasks: false,
    reason: ''
  };
  assistant.checked = true;
}

async function start(enabled = true, testing = false) {
  const pinia = createPinia();
  setActivePinia(pinia);
  login(10, testing);
  status(enabled, testing);
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/', component: { template: '<div />' } }]
  });
  await router.push('/');
  const wrapper = mount(DesktopBridge, { props: { identityCurrent: true }, global: { plugins: [pinia, router] } });
  const bell = useNotificationsStore();
  if (!enabled || testing) bell.start();
  dispose = () => {
    wrapper.unmount();
    bell.stop();
    disposePinia(pinia);
  };
  await flushPromises();
  return { bell, assistant: useAssistantStore(), messages: useAssistantMessagesStore() };
}

beforeEach(() => {
  localStorage.clear();
  vi.useFakeTimers({ now });
  vi.resetAllMocks();
  vi.stubGlobal('erpDesktop', {
    version: 2,
    notify,
    setRobot: robot,
    onHeartbeat(fn: () => void) {
      tick = fn;
      return vi.fn();
    },
    onNoticeClick(fn: (key: string) => void) {
      click = fn;
      return vi.fn();
    },
    onRobotClick(fn: () => void) {
      openRobot = fn;
      return vi.fn();
    }
  });
  vi.mocked(api.fetchTodoNumbers).mockResolvedValue({ unread: 0, listed: true });
  vi.mocked(api.fetchMessages).mockResolvedValue({ data: [], count: 0, page: 1, unread: 0 });
  read.mockResolvedValue([]);
  unread.mockResolvedValue(0);
  page.mockResolvedValue({ data: [], count: 0, page: 1, page_size: 10 });
});

afterEach(() => {
  dispose();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('电脑端和网页联动', () => {
  it('普通浏览器不接管消息，仍有原来的一分钟轮询', async () => {
    vi.unstubAllGlobals();
    await start();
    expect(read).toHaveBeenCalledOnce();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(read).toHaveBeenCalledTimes(2);
    expect(notify).not.toHaveBeenCalled();
  });

  it('后台只随心跳查，重开不重复弹，点击单条打开消息，合并和机器人打开列表', async () => {
    const first = message({ event_code: 'DEMO', title: '示例单据变更' });
    read.mockResolvedValueOnce([first]);
    vi.mocked(api.openMessage).mockResolvedValue({ ...first, link: null });
    await start();
    expect(notify).toHaveBeenCalledWith({ key: first.id, text: first.title });
    click(first.id);
    await flushPromises();
    expect(api.openMessage).toHaveBeenCalledWith(first.id);
    dispose();
    read.mockResolvedValueOnce([first]);
    const { assistant } = await start();
    expect(notify).toHaveBeenCalledOnce();
    await vi.advanceTimersByTimeAsync(120_000);
    expect(read).toHaveBeenCalledTimes(2);
    vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
    const created = '2026-12-26T01:01:00Z';
    read.mockResolvedValueOnce([1, 2, 3].map(() => message({ event_code: 'DEMO', created_at: created })));
    tick();
    await flushPromises();
    expect(notify).toHaveBeenLastCalledWith({ key: 'list', text: '有 3 条新消息' });
    expect(robot).toHaveBeenLastCalledWith({ face: 'unread', count: 0 });
    openRobot();
    expect(assistant.view).toBe('messages');
    assistant.view = 'chat';
    click('list');
    expect(assistant.view).toBe('messages');
  });

  it('正在看消息时不弹，已经等着的 BOM 也不在关闭列表后补弹', async () => {
    read.mockResolvedValueOnce([message({ created_at: new Date(now).toISOString() })]);
    const { assistant, messages } = await start();
    messages.show();
    read.mockResolvedValueOnce([message({ event_code: 'DEMO' })]);
    tick();
    await flushPromises();
    assistant.opened = false;
    vi.advanceTimersByTime(600_000);
    tick();
    await flushPromises();
    expect(notify).not.toHaveBeenCalled();
  });

  it('总开关关了走铃铛，首次从现在算起，数量增加才取第一页，点提醒打开面板', async () => {
    unread.mockResolvedValue(3);
    const { bell } = await start(false);
    expect(read).not.toHaveBeenCalled();
    expect(page).not.toHaveBeenCalled();
    const item = (id: string, time: number): NotificationItem => ({
      ...message({ id, created_at: new Date(time).toISOString(), event_code: 'DEMO' }),
      target: null,
      channel_status: {}
    });
    unread.mockResolvedValue(4);
    page.mockResolvedValue({
      data: [item('new', now + 1000), item('old', now - 1)],
      count: 2,
      page: 1,
      page_size: 10
    });
    tick();
    await flushPromises();
    expect(page).toHaveBeenCalledOnce();
    expect(notify).toHaveBeenCalledWith({ key: 'new', text: 'HT90001 的 BOM 改了' });
    tick();
    await flushPromises();
    expect(page).toHaveBeenCalledOnce();
    click('new');
    expect(bell.opened).toBe(true);
  });

  it('切换身份不查任一消息源，不显示机器人', async () => {
    await start(true, true);
    tick();
    await flushPromises();
    expect(read).not.toHaveBeenCalled();
    expect(unread).not.toHaveBeenCalled();
    expect(notify).not.toHaveBeenCalled();
    expect(robot.mock.calls.every(([value]) => value === null)).toBe(true);
  });

  it('换人后不采用原账号的晚到结果，不把之前的待办或消息再发回桌面', async () => {
    let finish!: (value: AssistantMessage[]) => void;
    read.mockReturnValueOnce(
      new Promise(resolve => {
        finish = resolve;
      })
    );
    const { messages } = await start();
    login(11);
    await flushPromises();
    finish([message({ event_code: 'DEMO' })]);
    await flushPromises();
    expect(messages.fresh).toEqual([]);
    expect(notify).not.toHaveBeenCalled();
    expect(robot).toHaveBeenCalledWith(null);
  });

  it('断网和 5xx 不报过期，业务 401 在身份清除前只提醒一次', async () => {
    await start();
    for (const error of [new Error('断网'), { isAxiosError: true, response: { status: 503 } }]) {
      read.mockRejectedValueOnce(error);
      tick();
      await flushPromises();
    }
    expect(notify).not.toHaveBeenCalled();
    read.mockImplementationOnce(async () => {
      useAuthStore().handleUnauthenticatedBusinessResponse();
      throw new Error('旧身份的响应已取消');
    });
    tick();
    await flushPromises();
    tick();
    expect(notify).toHaveBeenCalledExactlyOnceWith({ key: 'expired', text: '登录已过期，请重新登录' });
  });

  it('主动退出只清状态，不提示过期', async () => {
    await start();
    useAuthStore().clearAuthentication();
    await flushPromises();
    tick();
    expect(robot).toHaveBeenLastCalledWith(null);
    expect(notify).not.toHaveBeenCalled();
  });
});
