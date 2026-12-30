import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/assistant';
import { fetchMyTodoNumbers } from '@/api/myTodos';
import { useAssistantStore } from '@/store/modules/assistant';
import { CHECK_EVERY, useAssistantMessagesStore } from '@/store/modules/assistant-messages';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import { localStg } from '@/utils/storage';
import { useAuthStore } from '@/stores/auth';
import { guideRequested, requestGuide } from '@/components/guide/guide-request';
import type { MyTodoNumber } from '@/types/myTodos';
import type { AssistantMessage, AssistantPick, AssistantPickField, AssistantShortcuts } from '@/types/assistant';
import AssistantWindow from './assistant-window.vue';
import { message, runningTurn } from './message-fixture';
import MascotFace from './mascot-face.vue';
import { SLEEP_AFTER } from './mood';
import { HOP, IDLE, TALK } from './use-mascot-talk';

vi.mock('@/api/assistant');
vi.mock('@/api/menuTodos');
vi.mock('@/api/myTodos');
const mocked = vi.mocked(api);
const numbers = vi.mocked(fetchMyTodoNumbers);
const page = { template: '<div />' };
const report = { title: '登记报工', path: '/workshop/reports', guide: { name: '报工', key: 'report', keyword: '' } };
const wage = { title: '新建工价', path: '/workshop/wages', guide: { name: '定工价', key: 'wage', keyword: '' } };
const given: AssistantShortcuts = {
  do: [report, wage],
  ask: ['今天报了多少工？'],
  hints: [
    { path: '/workshop/reports', text: '要登记报工吗？我带你做。', do: [report], ask: '' },
    { path: '/workshop/plans', text: '要登记报工还是新建工价？我带你做。', do: [report, wage], ask: '' }
  ]
};
const watched = (values: Partial<AssistantMessage> = {}) =>
  message({ source: 'WATCH', source_label: '我帮你盯的', title: 'HT90001 的喷塑回齐了', ...values });

let mounted: Awaited<ReturnType<typeof start>>;
interface Given {
  groups: MyTodoNumber[];
  unread: number;
}
const noTodos: Given = { groups: [], unread: 0 };
/** 前两类用菜单角标的数，第三类是另算的，第四类他没有权限（角标里没有） */
const waiting = (unread = 0): Given => ({
  unread,
  groups: [
    { label: '逾期没到的采购', path: '/other', badge: ['counts', 'purchase-tracking'] },
    {
      label: '该开、还没开的车缝外协单',
      path: '/workshop/reports',
      badge: ['outsourcing', 'SEWING'],
      guide: { name: '新建车缝外发单', key: 'sewing-order', keyword: '' }
    },
    { label: '派给我的工作', count: 1, path: '/other' },
    { label: '待审核的开发信', path: '/other', badge: ['counts', 'outreach-sequences'] }
  ]
});
async function start({
  news = [] as AssistantMessage[],
  path = '/',
  status = {},
  todos = noTodos,
  badges = true
} = {}) {
  setActivePinia(createPinia());
  const router = createRouter({
    history: createMemoryHistory(),
    routes: ['/', '/other', '/workshop/reports', '/workshop/plans', '/workshop/wages'].map(value => ({
      path: value,
      component: page
    }))
  });
  await router.push(path);
  mocked.fetchShortcuts.mockResolvedValue(given);
  if (todos) {
    mocked.fetchTodoNumbers.mockResolvedValue({ unread: todos.unread, listed: true });
    numbers.mockResolvedValue(todos.groups);
  } else numbers.mockRejectedValue(new Error('没取到'));
  mocked.fetchNewMessages.mockResolvedValueOnce(news).mockResolvedValue([]);
  mocked.fetchMessages.mockResolvedValue({ data: news, count: news.length, page: 1, unread: news.length });
  mocked.fetchAssistantStatus.mockResolvedValue({
    can_use: true,
    can_manage: false,
    enabled: true,
    testing: false,
    remembers: false,
    reads_files: false,
    reads_originals: false,
    runs_tasks: false,
    reason: '',
    ...status
  });
  useAuthStore().user = {
    id: 7,
    display_name: '钱示例',
    employee: null,
    permissions: [],
    roles: [],
    groups: []
  } as never;
  Object.assign(
    useMenuTodoStore(),
    { ready: true, loaded: badges },
    badges && { counts: { 'purchase-tracking': 2 }, outsourcing: { SEWING: 2 } }
  );
  const assistant = useAssistantStore();
  await assistant.syncIdentity('7:0');
  const wrapper = mount(AssistantWindow, { global: { plugins: [router, ElementPlus] }, attachTo: document.body });
  await flushPromises();
  const mascot = () => wrapper.get<HTMLElement>('[data-testid="assistant-mascot"]');
  const bubble = () => wrapper.find<HTMLElement>('[data-testid="assistant-bubble"]');
  return { wrapper, router, assistant, messages: useAssistantMessagesStore(), mascot, bubble };
}
async function wait(milliseconds: number) {
  await vi.advanceTimersByTimeAsync(milliseconds);
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.useFakeTimers({ now: new Date('2026-12-26T01:30:00Z') });
  localStorage.clear();
  window.innerWidth = 1400;
  window.innerHeight = 900;
});
afterEach(() => {
  mounted.assistant.stopPolling();
  mounted.wrapper.unmount();
  requestGuide();
  document.body.innerHTML = '';
  vi.useRealTimers();
});

describe('小助手提醒等着办的事', () => {
  const count = () => mounted.wrapper.find('[data-testid="assistant-count"]');

  it('进来说一句总数，留着数字；点开列出是哪几类，能接着带他办', async () => {
    mounted = await start({ news: [watched()], todos: waiting(4) });
    expect(mounted.bubble().text()).toBe('有 5 件事等着办，4 条消息没看');
    expect(count().text()).toBe('5');
    expect(mounted.mascot().attributes('aria-label')).toContain('有 5 件事等着办');
    await wait(HOP);
    expect(mounted.bubble().text()).toBe('有 5 件事等着办，4 条消息没看'); // 新消息已经算在里面，不再抢着说
    await mounted.bubble().trigger('click');
    await flushPromises();
    const card = mounted.wrapper.get('[aria-label="我的待办"]');
    expect(card.findAll('strong').map(item => item.text())).toEqual([
      '逾期没到的采购',
      '该开、还没开的车缝外协单',
      '派给我的工作'
    ]);
    await card.get('button[aria-label="去办 该开、还没开的车缝外协单"]').trigger('click');
    await flushPromises();
    expect(guideRequested()).toMatchObject({ path: '/workshop/reports', key: 'sewing-order' });
  });

  it('一天只说一次，数字一直在；鼠标放上去再说', async () => {
    mounted = await start({ todos: waiting() });
    expect(mounted.bubble().text()).toBe('有 5 件事等着办');
    mounted.wrapper.unmount();
    mounted = await start({ todos: waiting() });
    expect(mounted.bubble().exists()).toBe(false);
    expect(count().text()).toBe('5');
    await mounted.mascot().trigger('pointerenter');
    expect(mounted.bubble().text()).toBe('有 5 件事等着办');
    mounted.wrapper.unmount();
    vi.setSystemTime(new Date('2026-12-27T01:30:00Z'));
    mounted = await start({ todos: waiting() });
    expect(mounted.bubble().text()).toBe('有 5 件事等着办');
  });

  it('只有消息就只说消息；都没有就不说话，也没有数字', async () => {
    mounted = await start({ todos: { ...noTodos, unread: 2 } });
    expect(mounted.bubble().text()).toBe('有 2 条消息没看');
    expect(count().exists()).toBe(false);
    await mounted.bubble().trigger('click');
    expect(mounted.assistant.view).toBe('messages');
    mounted.wrapper.unmount();
    localStorage.clear();
    mounted = await start();
    expect(mounted.bubble().exists()).toBe(false);
  });

  it('办完了数字跟着少；切换成别人的身份也提醒，算的是那位的', async () => {
    mounted = await start({ status: { testing: true }, todos: waiting(3) });
    expect(mounted.bubble().text()).toBe('有 5 件事等着办，3 条消息没看');
    const menu = useMenuTodoStore();
    menu.outsourcing = { SEWING: 1 }; // 角标一变就跟着变，不用再取
    await flushPromises();
    expect(count().text()).toBe('4');
    expect(numbers).toHaveBeenCalledOnce();
    numbers.mockResolvedValue([
      { label: '派给我的工作', count: 3, path: '/other' },
      { label: '逾期的车缝作业计划', count: 9, path: '/other', late: true } // 过了日子的不算进数字
    ]);
    menu.changes += 1;
    await flushPromises();
    expect(count().text()).toBe('3');
    expect(mocked.fetchNewMessages).not.toHaveBeenCalled();
  });

  it('角标没取到时不按少算的数说，也不算说过；取到了再说', async () => {
    mounted = await start({ news: [watched()], todos: waiting() });
    mounted.wrapper.unmount();
    localStorage.clear();
    mounted = await start({ news: [watched()], todos: waiting(), badges: false });
    await wait(HOP);
    expect(mounted.bubble().text()).toBe('HT90001 的喷塑回齐了'); // 新消息照常说
    Object.assign(useMenuTodoStore(), { loaded: true, counts: { 'purchase-tracking': 2 }, outsourcing: { SEWING: 2 } });
    await flushPromises();
    expect(mounted.bubble().text()).toBe('有 5 件事等着办');
  });

  it('数字没取到，新消息照样说', async () => {
    mounted = await start({ news: [watched()] });
    mounted.wrapper.unmount();
    localStorage.clear();
    mocked.fetchTodoNumbers.mockReset();
    numbers.mockReset();
    mounted = await start({ news: [watched()], todos: undefined as never });
    await wait(HOP);
    expect(mounted.bubble().text()).toBe('HT90001 的喷塑回齐了');
  });
});

describe('小助手有新消息时', () => {
  it('先跳，停下来再说一句；说完收起，信封还在，看过“消息”才没有', async () => {
    mounted = await start({ news: [watched()] });
    const { mascot, bubble, assistant } = mounted;
    expect(mascot().classes()).toEqual(expect.arrayContaining(['is-hopping', 'is-unread']));
    expect(bubble().exists()).toBe(false);
    await wait(HOP);
    expect(mascot().classes()).not.toContain('is-hopping');
    expect(bubble().text()).toBe('HT90001 的喷塑回齐了');
    await wait(TALK);
    expect(bubble().exists()).toBe(false);
    expect(mascot().classes()).toContain('is-unread');
    await mascot().trigger('click');
    await flushPromises();
    expect(assistant.view).toBe('messages');
    assistant.opened = false;
    await flushPromises();
    expect(mascot().classes()).toContain('is-idle');
    expect(localStg.get('assistantSeen')).toEqual({ 7: '2026-12-26T01:00:00Z' });
  });

  it('点那句话直接打开那条，放在新对话最上面，问的时候带上', async () => {
    const item = watched();
    mounted = await start({ news: [item] });
    mocked.openMessage.mockResolvedValue({
      ...item,
      read_at: '2026-12-26T01:31:00Z',
      link: { title: '生产任务单 HT90001', path: '/other', label: '打开这张单' }
    });
    await wait(HOP);
    await mounted.bubble().trigger('click');
    await flushPromises();
    const { wrapper, assistant, messages, router } = mounted;
    expect(assistant.opened).toBe(true);
    expect(wrapper.get('[aria-label="接着问的消息"]').text()).toContain('我帮你盯的');
    expect(messages.unread).toBe(0);
    mocked.askAssistant.mockRejectedValueOnce(new Error('断了'));
    await assistant.send('能按时交吗？', '/');
    expect(assistant.about?.id).toBe(item.id); // 没发出去，消息还在
    expect(mocked.askAssistant).toHaveBeenCalledWith({ question: '能按时交吗？', page: '/', message_id: item.id });
    await wrapper
      .findAll('button')
      .find(button => button.text().includes('打开这张单'))!
      .trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.path).toBe('/other');
  });

  it('定时报的打开那一段对话', async () => {
    const item = watched({ source: 'SCHEDULE', source_label: '定时报的', title: '每日简报', conversation_id: 'c9' });
    mounted = await start({ news: [item] });
    mocked.openMessage.mockResolvedValue({ ...item, read_at: '2026-12-26T01:31:00Z', link: null });
    mocked.fetchConversation.mockResolvedValue({
      id: 'c9',
      title: '每日简报',
      last_turn_at: '',
      active: false,
      turns: []
    });
    await wait(HOP);
    expect(mounted.bubble().text()).toBe('每日简报好了');
    await mounted.bubble().trigger('click');
    await flushPromises();
    expect(mocked.fetchConversation).toHaveBeenCalledWith('c9');
  });

  it('每分钟看一次有没有新的，从上一条往后问；开着“消息”时直接加进去，不跳', async () => {
    mounted = await start({ news: [watched()] });
    expect(mocked.fetchNewMessages).toHaveBeenCalledTimes(1);
    mocked.fetchNewMessages.mockResolvedValueOnce([message({ created_at: '2026-12-26T01:31:00Z' })]);
    mounted.messages.show();
    await wait(CHECK_EVERY);
    expect(mocked.fetchNewMessages).toHaveBeenLastCalledWith('2026-12-26T01:00:00Z');
    expect(mounted.messages.items).toHaveLength(2);
    expect(mounted.messages.fresh).toHaveLength(0);
    expect(mounted.messages.arrivals).toBe(1);
  });

  it('管理员用别人的身份测试时，没有消息这一页，也不去取', async () => {
    mounted = await start({ status: { testing: true } });
    expect(mocked.fetchNewMessages).not.toHaveBeenCalled();
    expect(mounted.wrapper.find('[role="tablist"]').exists()).toBe(false);
  });
});

describe('消息页', () => {
  it('标题在左，谁交代的在右；同一种 ERP 通知叠起来，点开再看', async () => {
    mounted = await start({ news: [watched(), message(), message()] });
    mounted.messages.show();
    await flushPromises();
    const rows = () => mounted.wrapper.findAll('.row');
    expect(rows()).toHaveLength(2);
    expect(rows()[0]!.get('.row-title').text()).toBe('HT90001 的喷塑回齐了');
    expect(rows()[0]!.get('.row-side').text()).toBe('我帮你盯的');
    expect(rows()[1]!.text()).toContain('2 条');
    await rows()[1]!.trigger('click');
    expect(rows()).toHaveLength(4);
    mocked.readAllMessages.mockResolvedValue();
    await mounted.wrapper
      .findAll('button')
      .find(button => button.text() === '全部标为已读')!
      .trigger('click');
    await flushPromises();
    expect(mounted.wrapper.findAll('.is-new')).toHaveLength(0);
  });
});

describe('快捷指令和搭话', () => {
  it('刚打开时打招呼；带你办的打开页面开始引导，直接问的替他问', async () => {
    mounted = await start();
    mounted.assistant.opened = true;
    await flushPromises();
    const { wrapper, router } = mounted;
    expect(wrapper.text()).toContain('钱示例，');
    const press = (text: string) =>
      wrapper
        .findAll('.chip')
        .find(chip => chip.text() === text)!
        .trigger('click');
    await press('今天报了多少工？');
    expect(mocked.askAssistant).toHaveBeenCalledWith({ question: '今天报了多少工？', page: '/' });
    await press('新建工价');
    await flushPromises();
    expect(router.currentRoute.value.path).toBe('/workshop/wages');
    expect(guideRequested()?.key).toBe('wage');
  });

  it('停在能带着办的页面才搭话，不跳；同一页一天一次', async () => {
    mounted = await start({ path: '/workshop/reports' });
    await wait(IDLE);
    expect(mounted.bubble().text()).toBe('要登记报工吗？我带你做。');
    expect(mounted.mascot().classes()).not.toContain('is-hopping');
    await mounted.router.push('/other');
    await flushPromises();
    expect(mounted.bubble().exists()).toBe(false);
    await mounted.router.push('/workshop/reports');
    await wait(IDLE);
    expect(mounted.bubble().exists()).toBe(false);
  });

  it('正在填表不插嘴，填完停下来再说；点叉以后这一页都不说', async () => {
    mounted = await start({ path: '/workshop/reports' });
    const input = document.createElement('input');
    document.body.append(input);
    input.focus();
    await wait(IDLE);
    expect(mounted.bubble().exists()).toBe(false);
    input.blur();
    await wait(IDLE);
    expect(mounted.bubble().exists()).toBe(true);
    await mounted.wrapper.get('[aria-label="这一页不用再提"]').trigger('click');
    expect(localStg.get('assistantHints')?.off).toEqual(['/workshop/reports']);
    vi.setSystemTime(new Date('2026-12-28T01:30:00Z'));
    await mounted.router.push('/other');
    await mounted.router.push('/workshop/reports');
    await wait(IDLE);
    expect(mounted.bubble().exists()).toBe(false);
  });

  it('正说着新消息，等说完再搭话', async () => {
    mounted = await start({ path: '/workshop/reports', news: [watched()] });
    await wait(HOP);
    await mounted.mascot().trigger('pointerenter'); // 鼠标放着，话不走
    await wait(IDLE);
    expect(mounted.bubble().text()).toBe('HT90001 的喷塑回齐了');
    await mounted.mascot().trigger('pointerleave');
    await wait(IDLE);
    expect(mounted.bubble().text()).toBe('要登记报工吗？我带你做。');
  });

  it('一页能办好几件的，点了打开让他挑', async () => {
    mounted = await start({ path: '/workshop/plans' });
    await wait(IDLE);
    await mounted.bubble().trigger('click');
    await flushPromises();
    expect(mounted.assistant.opened).toBe(true);
    expect(mounted.wrapper.findAll('.chip')).toHaveLength(3);
  });
});

describe('小助手的样子', () => {
  /** 收着时看小助手，开着时看标题旁边那个 */
  const mood = () =>
    mounted.wrapper
      .findAllComponents(MascotFace)
      .at(mounted.assistant.opened ? 0 : -1)!
      .props('mood');

  it('久了没人动就睡着，动一下就醒；搭话时嘴在动', async () => {
    mounted = await start({ path: '/other' });
    expect(mood()).toBe('idle');
    await wait(SLEEP_AFTER + 10_000);
    expect(mood()).toBe('sleeping');
    window.dispatchEvent(new Event('pointermove'));
    await flushPromises();
    expect(mood()).toBe('waking');
    await wait(3_000);
    expect(mood()).toBe('idle');
    await mounted.router.push('/workshop/reports');
    await wait(IDLE);
    expect(mood()).toBe('speaking');
  });

  it('开着时：他打字在听，等的时候在想，答的时候嘴在动', async () => {
    mounted = await start();
    const { assistant } = mounted;
    assistant.opened = true;
    assistant.draft = '圆管';
    await flushPromises();
    expect(mood()).toBe('listening');
    assistant.draft = '';
    assistant.turns = [runningTurn()];
    await flushPromises();
    expect(mood()).toBe('thinking');
    assistant.turns = [runningTurn('还有 320 根')];
    await flushPromises();
    expect(mood()).toBe('speaking');
    assistant.turns = [];
    await flushPromises();
    expect(mood()).toBe('idle');
  });
});

describe('答完以后的下一步', () => {
  const done = (id: string) => ({
    ...runningTurn('还差 200 支。'),
    id,
    active: false,
    status: 'DONE' as const,
    followups: [
      { key: 'watch_out', title: '盯回货', used: false },
      { key: 'go_buy', title: '去下采购单', used: false }
    ]
  });
  const chips = () => mounted.wrapper.findAll('[aria-label="下一步"] .chip');

  it('只在最后一问下面；点了只传是哪一个，点过的不再显示', async () => {
    mounted = await start();
    const { assistant } = mounted;
    assistant.opened = true;
    assistant.conversationId = 'c1';
    assistant.turns = [done('t1'), done('t2')];
    await flushPromises();
    expect(chips().map(chip => chip.text())).toEqual(['盯回货', '去下采购单']);
    mocked.pressFollowup.mockResolvedValueOnce({ turn: null, action: { title: '采购单', path: '/other', now: true } });
    await chips()[1]!.trigger('click');
    await flushPromises();
    expect(mocked.pressFollowup).toHaveBeenCalledWith('t2', 'go_buy');
    expect(mounted.router.currentRoute.value.path).toBe('/other');
    expect(chips().map(chip => chip.text())).toEqual(['盯回货']);
    mocked.pressFollowup.mockResolvedValueOnce({ turn: { ...runningTurn(), id: 't3' }, action: null });
    await chips()[0]!.trigger('click');
    await flushPromises();
    expect(assistant.activeTurn?.id).toBe('t3');
    expect(chips()).toHaveLength(0);
  });

  it('没成功要说出来，按钮还在', async () => {
    mounted = await start();
    mounted.assistant.opened = true;
    mounted.assistant.turns = [done('t1')];
    await flushPromises();
    mocked.pressFollowup.mockRejectedValueOnce(new Error('断了'));
    await chips()[0]!.trigger('click');
    await flushPromises();
    expect(mounted.wrapper.text()).toContain('没有成功，请再试一次。');
    expect(chips()).toHaveLength(2);
  });
});

describe('选项卡', () => {
  const field = (values: Partial<AssistantPickField> = {}): AssistantPickField => ({
    name: 'task_number',
    label: '哪张单',
    kind: 'CHOICE',
    many: false,
    optional: false,
    aside: '',
    typed: '别的单，打单号',
    hint: '',
    rows: [
      { value: 'HT90001', label: 'HT90001', note: '交期 12-21' },
      { value: 'HT90002', label: 'HT90002', note: '' }
    ],
    more: 0,
    ...values
  });
  const pickOf = (values: Partial<AssistantPick> = {}): AssistantPick => ({
    id: 'p1',
    label: '派工作',
    state: 'WAITING',
    expires_at: '2099-01-01T00:00:00Z',
    fields_to_pick: [field()],
    chosen: [],
    outcome: '',
    proposal_id: null,
    left: 0,
    ...values
  });
  const turnWith = (pick: AssistantPick) => ({
    ...runningTurn('请在下面选。'),
    active: false,
    status: 'DONE' as const,
    picks: [pick]
  });
  const options = () => mounted.wrapper.findAll('.pick-card .option');
  const confirmButton = () => mounted.wrapper.findAll('.pick-card button').find(item => item.text() === '选好了')!;

  async function show(pick: AssistantPick) {
    mounted = await start();
    mounted.assistant.opened = true;
    mounted.assistant.conversationId = 'c1';
    mounted.assistant.turns = [turnWith(pick)];
    await flushPromises();
  }

  it('只有一项时点了就接着办，要打开的页面马上打开', async () => {
    await show(pickOf());
    mocked.choosePick.mockResolvedValueOnce({
      turn: turnWith(pickOf({ state: 'CHOSEN', fields_to_pick: [], chosen: [{ label: '哪张单', text: 'HT90001' }] })),
      action: { title: '采购单', path: '/other', now: true }
    });
    await options()[0]!.trigger('click');
    await flushPromises();
    expect(mocked.choosePick).toHaveBeenCalledWith('p1', { task_number: { values: ['HT90001'], text: '' } });
    expect(mounted.router.currentRoute.value.path).toBe('/other');
    expect(options()).toHaveLength(0);
    expect(mounted.wrapper.text()).toContain('派工作，已选：HT90001');
  });

  it('几项的要都选好才能点“选好了”；能选几个的可以全选', async () => {
    await show(
      pickOf({
        fields_to_pick: [
          field({ name: 'numbers', label: '哪几项', many: true, typed: '' }),
          field({ name: 'reason', label: '原因', kind: 'TEXT', rows: [], typed: '会写进单据' })
        ]
      })
    );
    expect(confirmButton().attributes('disabled')).toBeDefined();
    await mounted.wrapper
      .findAll('.pick-card button')
      .find(item => item.text().startsWith('全选'))!
      .trigger('click');
    expect(options().map(item => item.attributes('aria-pressed'))).toEqual(['true', 'true']);
    expect(confirmButton().attributes('disabled')).toBeDefined();
    await mounted.wrapper.get('.pick-card textarea').setValue('等客户确认颜色');
    mocked.choosePick.mockRejectedValueOnce(new Error('断了'));
    await confirmButton().trigger('click');
    await flushPromises();
    expect(mocked.choosePick).toHaveBeenCalledWith('p1', {
      numbers: { values: ['HT90001', 'HT90002'], text: '' },
      reason: { values: [], text: '等客户确认颜色' }
    });
    expect(mounted.wrapper.get('.pick-card').text()).toContain('没有成功，请再试一次。');
  });

  it('自己打的和点的二选一；作废的、过期的不能再点；这一批办完能接着下一批', async () => {
    await show(
      pickOf({
        fields_to_pick: [
          field(),
          field({
            name: 'due_date',
            label: '哪天要',
            kind: 'DATE',
            typed: '',
            rows: [{ value: '2026-12-27', label: '明天', note: '' }]
          })
        ]
      })
    );
    await options()[0]!.trigger('click');
    await mounted.wrapper.get('.pick-card input[aria-label="哪张单，自己打"]').setValue('HT90007');
    expect(options()[0]!.attributes('aria-pressed')).toBe('false');
    mounted.assistant.turns = [turnWith(pickOf({ state: 'VOID', fields_to_pick: [] }))];
    await flushPromises();
    expect(mounted.wrapper.text()).toContain('派工作：没有选，已作废');
    mounted.assistant.turns = [turnWith(pickOf({ expires_at: '2020-01-01T00:00:00Z' }))];
    await flushPromises();
    expect(mounted.wrapper.text()).toContain('过了 30 分钟');
    mounted.assistant.turns = [turnWith(pickOf({ state: 'CHOSEN', fields_to_pick: [], left: 7 }))];
    await flushPromises();
    mocked.nextPicks.mockResolvedValueOnce({ turn: turnWith(pickOf({ id: 'p2' })), action: null });
    await mounted.wrapper
      .findAll('button')
      .find(item => item.text().startsWith('接着下一批'))!
      .trigger('click');
    await flushPromises();
    expect(mocked.nextPicks).toHaveBeenCalledWith('p1');
    expect(options()).toHaveLength(2);
  });
});
