import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/assistant';
import { useAssistantStore } from '@/store/modules/assistant';
import { localStg } from '@/utils/storage';
import { requestGuide } from '@/components/guide/guide-request';
import { markGuideStart } from '@/components/guide/guide-running';
import type { AssistantTurn } from '@/types/assistant';
import AssistantWindow from './assistant-window.vue';

vi.mock('@/api/assistant');
const mocked = vi.mocked(api);
const page = { template: '<div />' };
const asking = {
  id: 't1',
  conversation_id: 'c1',
  question: '圆管还有多少？',
  status: 'RUNNING',
  active: true,
  queue_ahead: 0,
  answer: '',
  error: '',
  links: {},
  actions: [],
  followups: [],
  warnings: [],
  steps: [],
  memories: [],
  uploads: [],
  exports: [],
  drafts: [],
  picks: [],
  proposals: [],
  tasks: [],
  watches: [],
  schedules: [],
  unfinished: false,
  created_at: '2026-12-25T06:00:00Z',
  finished_at: null
} as unknown as AssistantTurn;

async function open(status = {}) {
  mocked.fetchShortcuts.mockResolvedValue({ do: [], ask: [], hints: [] });
  mocked.fetchNewMessages.mockResolvedValue([]);
  setActivePinia(createPinia());
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: page },
      { path: '/other', component: page }
    ]
  });
  await router.push('/');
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
  const assistant = useAssistantStore();
  await assistant.syncIdentity('1:0');
  const wrapper = mount(AssistantWindow, { global: { plugins: [router, ElementPlus] }, attachTo: document.body });
  const chat = () => wrapper.get<HTMLElement>('[data-testid="assistant-window"]');
  const mascot = () => wrapper.find<HTMLElement>('[data-testid="assistant-mascot"]');
  return { wrapper, router, assistant, chat, mascot };
}
const pointer = (type: string, x: number, y: number) =>
  new MouseEvent(type, { clientX: x, clientY: y, button: 0, bubbles: true });
function dragFrom(element: Element, by: { x: number; y: number }) {
  element.dispatchEvent(pointer('pointerdown', 500, 400));
  window.dispatchEvent(pointer('pointermove', 500 + by.x, 400 + by.y));
  window.dispatchEvent(pointer('pointerup', 500 + by.x, 400 + by.y));
}

describe('浮动聊天窗', () => {
  let mounted: Awaited<ReturnType<typeof open>>;
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
    window.innerWidth = 1400;
    window.innerHeight = 900;
  });
  afterEach(() => {
    mounted.assistant.stopPolling();
    mounted.wrapper.unmount();
    requestGuide();
    document.body.innerHTML = '';
  });

  it('平时只有小助手，点一下打开，收起又变回来；刷新后还是上次的样子', async () => {
    mounted = await open();
    expect(mounted.chat().isVisible()).toBe(false);
    await mounted.mascot().trigger('click');
    expect(mounted.chat().isVisible()).toBe(true);
    expect(mounted.mascot().exists()).toBe(false);
    mounted.wrapper.unmount();
    mounted = await open();
    expect(mounted.chat().isVisible()).toBe(true);
    await mounted.wrapper.get('[aria-label="收起"]').trigger('click');
    expect(mounted.mascot().exists()).toBe(true);
  });

  it('按住标题栏能拖，按住标题栏上的按钮不拖；拖边改大小；都记住', async () => {
    mounted = await open();
    mounted.assistant.opened = true;
    await flushPromises();
    dragFrom(mounted.wrapper.get('.panel-header').element, { x: -200, y: -50 });
    await flushPromises();
    expect(mounted.chat().element.style.right).toBe('224px');
    expect(localStg.get('assistantWindow')).toMatchObject({ right: 224, bottom: 122 });
    dragFrom(mounted.wrapper.get('.panel-header button').element, { x: -200, y: 0 });
    await flushPromises();
    expect(mounted.chat().element.style.right).toBe('224px');
    dragFrom(mounted.wrapper.get('[data-edge="w"]').element, { x: -100, y: 0 });
    await flushPromises();
    expect(mounted.chat().element.style.width).toBe('500px');
    expect(localStg.get('assistantWindow')?.width).toBe(500);
  });

  it('小助手拖完不算点开', async () => {
    mounted = await open();
    dragFrom(mounted.mascot().element, { x: -300, y: -100 });
    await mounted.mascot().trigger('click');
    expect(mounted.assistant.opened).toBe(false);
    expect(mounted.mascot().element.style.right).toBe('324px');
    await mounted.mascot().trigger('click');
    expect(mounted.assistant.opened).toBe(true);
  });

  it('换页面不收；引导开始时收起，中途自己打开的不再收', async () => {
    mounted = await open();
    mounted.assistant.opened = true;
    await mounted.router.push('/other');
    await flushPromises();
    expect(mounted.assistant.opened).toBe(true);
    requestGuide({ path: '/purchase-inbound', key: 'receiving', keyword: '' });
    await flushPromises();
    expect(mounted.assistant.opened).toBe(false);
    mounted.assistant.opened = true;
    requestGuide();
    await flushPromises();
    expect(mounted.assistant.opened).toBe(true);
    markGuideStart();
    await flushPromises();
    expect(mounted.assistant.opened).toBe(false);
  });

  it('小助手的样子跟着状态走，读屏也听得到', async () => {
    mounted = await open();
    const { assistant, mascot } = mounted;
    expect(mascot().attributes('aria-label')).toBe('打开智能体');
    assistant.turns = [asking];
    await flushPromises();
    expect(mascot().classes()).toContain('is-thinking');
    assistant.turns = [];
    assistant.unread = true;
    await flushPromises();
    expect(mascot().attributes('aria-label')).toBe('打开智能体，有新回答');
    await mascot().trigger('click');
    expect(assistant.unread).toBe(false);
    mounted.wrapper.unmount();
    localStorage.clear();
    mounted = await open({ enabled: false, reason: '关着' });
    expect(mounted.mascot().classes()).toContain('is-offline');
  });
});
