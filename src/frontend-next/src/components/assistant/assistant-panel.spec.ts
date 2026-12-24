import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/assistant';
import { useAssistantStore } from '@/store/modules/assistant';
import type { AssistantTurn } from '@/types/assistant';
import AssistantPanel from './assistant-panel.vue';

vi.mock('@/api/assistant');
const mocked = vi.mocked(api);
const page = { template: '<div />' };

const answered: AssistantTurn = {
  id: 't1',
  conversation_id: 'c1',
  number: 1,
  question: 'HT90001 卡在哪？',
  status: 'DONE',
  status_label: '已回答',
  active: false,
  queue_ahead: 0,
  answer: 'HT90001 还差 200 支。',
  error: '',
  links: { HT90001: '/production-tasks/1' },
  actions: [{ title: '采购跟踪', path: '/purchase-tracking', now: false }],
  warnings: ['考勤没有同步'],
  steps: [
    { position: 1, tool: 'outsourcing_status', label: '查外发', detail: 'HT90001', row_count: 1, succeeded: true }
  ],
  reported: false,
  report_note: '',
  created_at: '2026-12-24T06:00:00Z',
  finished_at: '2026-12-24T06:00:09Z'
};

async function mountPanel(status = {}) {
  setActivePinia(createPinia());
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: page },
      { path: '/production-tasks/:id', component: page },
      { path: '/purchase-tracking', component: page },
      { path: '/settings/assistant', name: 'settings-assistant', component: page }
    ]
  });
  await router.push('/');
  mocked.fetchAssistantStatus.mockResolvedValue({
    can_use: true,
    can_manage: false,
    enabled: true,
    testing: false,
    reason: '',
    ...status
  });
  const assistant = useAssistantStore();
  await assistant.syncIdentity('1:0');
  const wrapper = mount(AssistantPanel, { global: { plugins: [router, ElementPlus] }, attachTo: document.body });
  return { wrapper, router, assistant };
}

describe('对话栏', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    document.body.innerHTML = '';
  });

  it('显示查了什么、回答、单号链接和打开按钮', async () => {
    const { wrapper, router, assistant } = await mountPanel();
    assistant.conversationId = 'c1';
    assistant.turns = [answered];
    await flushPromises();
    expect(wrapper.text()).toContain('查外发');
    expect(wrapper.text()).toContain('数据提示 1 条');
    await wrapper.get('a[data-reference]').trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.path).toBe('/production-tasks/1');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '采购跟踪')!
      .trigger('click');
    await flushPromises();
    expect(router.currentRoute.value.path).toBe('/purchase-tracking');
  });

  it('回车发送，选字时的回车和 Shift+回车不发送', async () => {
    const { wrapper, assistant } = await mountPanel();
    mocked.askAssistant.mockResolvedValue({
      ...answered,
      status: 'QUEUED',
      active: true,
      answer: '',
      queue_ahead: 2,
      steps: [],
      actions: []
    });
    const input = wrapper.get('textarea');
    await input.setValue('卡在哪？');
    await input.trigger('keydown', { key: 'Enter', isComposing: true });
    await input.trigger('keydown', { key: 'Enter', shiftKey: true });
    expect(mocked.askAssistant).not.toHaveBeenCalled();
    await input.trigger('keydown', { key: 'Enter' });
    await flushPromises();
    expect(mocked.askAssistant).toHaveBeenCalledTimes(1);
    expect(assistant.draft).toBe('');
    expect(wrapper.text()).toContain('前面还有 2 个问题');
    expect(wrapper.findAll('button').some(button => button.text() === '停止')).toBe(true);
    assistant.stopPolling();
  });

  it('发送失败时把字还回来', async () => {
    const { wrapper, assistant } = await mountPanel();
    mocked.askAssistant.mockRejectedValue(new Error('断网'));
    await wrapper.get('textarea').setValue('卡在哪？');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(assistant.draft).toBe('卡在哪？');
    expect(wrapper.text()).toContain('没有发出去');
  });

  it('关着时说明原因且不能输入，管理员仍能进设置', async () => {
    const { wrapper } = await mountPanel({
      enabled: false,
      can_manage: true,
      reason: '企业智能体现在关着，请联系管理员。'
    });
    expect(wrapper.text()).toContain('现在关着');
    expect(wrapper.get('textarea').attributes('disabled')).toBeDefined();
    expect(wrapper.find('[aria-label="管理智能体"]').exists()).toBe(true);
  });
});
