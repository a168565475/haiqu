import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus, { ElMessageBox } from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/assistant';
import { useAssistantStore } from '@/store/modules/assistant';
import type { AssistantFile, AssistantTurn } from '@/types/assistant';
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
  memories: [],
  uploads: [],
  exports: [],
  drafts: [],
  proposals: [],
  tasks: [],
  unfinished: false,
  reported: false,
  report_note: '',
  created_at: '2026-12-24T06:00:00Z',
  finished_at: '2026-12-24T06:00:09Z'
};

const exported: AssistantFile = {
  id: 'e1',
  kind: 'EXPORT',
  name: '库存.xlsx',
  size_bytes: 2048,
  state: 'READY',
  error: '',
  created_at: '2026-12-24T06:00:00Z',
  expires_at: '2027-01-23T06:00:00Z'
};

async function mountPanel(status = {}) {
  setActivePinia(createPinia());
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: page },
      { path: '/production-tasks/:id', component: page },
      { path: '/purchase-tracking', component: page },
      { path: '/settings/assistant', name: 'settings-assistant', component: page },
      { path: '/assistant/mine', name: 'assistant-mine', component: page }
    ]
  });
  await router.push('/');
  mocked.fetchAssistantStatus.mockResolvedValue({
    can_use: true,
    can_manage: false,
    enabled: true,
    testing: false,
    remembers: true,
    reads_files: true,
    reads_originals: false,
    runs_tasks: false,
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

  it('同一个页面放了两次入口，只显示一个按钮', async () => {
    const { wrapper, assistant } = await mountPanel();
    const entry = { title: '计划排产', path: '/workshop/scheduling', now: false };
    assistant.turns = [{ ...answered, actions: [entry, ...answered.actions, entry] }];
    await flushPromises();
    const titles = wrapper.findAll('button').map(button => button.text());
    expect(titles.filter(title => title === '计划排产')).toHaveLength(1);
    expect(titles).toContain('采购跟踪');
  });

  it('备好的表写明有没有保存，保存后跟着变', async () => {
    const { wrapper, assistant } = await mountPanel();
    const draft = {
      id: 'd1',
      form: 'ISSUE',
      title: '生产领料单新建 HT90001',
      state: 'OPEN',
      saved_numbers: [],
      expires_at: '2026-12-24T06:30:00Z'
    } as const;
    assistant.conversationId = 'c1';
    assistant.turns = [{ ...answered, drafts: [{ ...draft, saved_numbers: [] }] }];
    await flushPromises();
    expect(wrapper.text()).toContain('生产领料单新建 HT90001：等你核对后保存');
    assistant.updateDraft({ ...draft, state: 'SAVED', saved_numbers: ['CLSH-1'] });
    await flushPromises();
    expect(wrapper.text()).toContain('生产领料单新建 HT90001：已保存');
    expect(wrapper.text()).not.toContain('CLSH-1'); // 领料单号是 ERP 自己编的，员工不认
  });

  it('后台任务：做到第几步、能停止；做完在这里显示结果，单号能点', async () => {
    const { wrapper, assistant } = await mountPanel();
    const task = {
      id: 'k1',
      goal: '下周要交的单一张张细看',
      status: 'RUNNING' as const,
      status_label: '处理中',
      active: true,
      steps: [
        { title: '查 HT90001', state: 'DONE' as const },
        { title: '查 HT90002', state: 'PART' as const },
        { title: '查 HT90003', state: 'WAITING' as const }
      ],
      answer: '',
      error: '',
      links: { HT90001: '/production-tasks/1' },
      created_at: '2026-12-25T06:00:00Z',
      finished_at: null
    };
    assistant.conversationId = 'c1';
    assistant.turns = [{ ...answered, tasks: [task] }];
    await flushPromises();
    const card = () => wrapper.get('section[aria-label="后台任务"]');
    expect(card().text()).toContain('处理中 2 / 3');
    expect(card().text()).toContain('查 HT90002（没有查完）');
    expect(card().text()).toContain('可以先关掉页面');
    mocked.stopTask.mockResolvedValue({
      ...task,
      status: 'STOPPED',
      status_label: '已停止',
      active: false,
      error: '你点了停止。'
    });
    await card()
      .findAll('button')
      .find(button => button.text() === '停止')!
      .trigger('click');
    await flushPromises();
    expect(mocked.stopTask).toHaveBeenCalledWith('k1');
    expect(card().text()).toContain('你点了停止。');
    expect(card().find('button').exists()).toBe(false);
    assistant.turns = [
      {
        ...answered,
        tasks: [
          {
            ...task,
            status: 'DONE',
            status_label: '做完了',
            active: false,
            answer: 'HT90001 还差 200 支。'
          }
        ]
      }
    ];
    await flushPromises();
    expect(card().get('a[data-reference]').attributes('href')).toBe('/production-tasks/1');
  });

  it('没查完的最后一问，开了后台任务才给“转到后台接着查完”', async () => {
    const { wrapper, assistant } = await mountPanel({ runs_tasks: true });
    const find = () => wrapper.findAll('button').find(button => button.text() === '转到后台接着查完');
    assistant.conversationId = 'c1';
    assistant.turns = [{ ...answered, unfinished: true }];
    await flushPromises();
    mocked.askAssistant.mockResolvedValue({
      ...answered,
      id: 't2',
      number: 2,
      question: '转到后台接着查完'
    });
    await find()!.trigger('click');
    await flushPromises();
    expect(mocked.askAssistant.mock.calls[0][0]).toMatchObject({
      question: '转到后台接着查完',
      conversation_id: 'c1'
    });
    expect(find()).toBeUndefined(); // 已经不是最后一问
    assistant.turns = [{ ...answered, unfinished: true }];
    assistant.status = { ...assistant.status!, runs_tasks: false };
    await flushPromises();
    expect(find()).toBeUndefined();
  });

  it('记住了什么可以当场撤销；没撤销成功就还在', async () => {
    const { wrapper, assistant } = await mountPanel();
    assistant.conversationId = 'c1';
    assistant.turns = [
      {
        ...answered,
        memories: [{ id: 'm1', kind: 'ALIAS', text: '大黑管 = 黑色圆管' }],
        steps: [
          { position: 1, tool: 'remember', label: '记住习惯和叫法', detail: '', row_count: null, succeeded: true }
        ]
      }
    ];
    await flushPromises();
    expect(wrapper.text()).toContain('已记住：大黑管 = 黑色圆管');
    expect(wrapper.text()).not.toContain('记住习惯和叫法');
    const undo = () => wrapper.get('button[aria-label="撤销 大黑管 = 黑色圆管"]').trigger('click');
    mocked.forget.mockRejectedValueOnce(new Error('断网'));
    await undo();
    await flushPromises();
    expect(wrapper.text()).toContain('已记住：大黑管 = 黑色圆管');
    mocked.forget.mockResolvedValueOnce(undefined);
    await undo();
    await flushPromises();
    expect(mocked.forget).toHaveBeenLastCalledWith('ALIAS', 'm1');
    expect(wrapper.text()).toContain('已撤销：大黑管 = 黑色圆管');
    expect(wrapper.text()).not.toContain('已记住');
  });

  const pick = async (wrapper: Awaited<ReturnType<typeof mountPanel>>['wrapper'], ...files: File[]) => {
    const input = wrapper.get<HTMLInputElement>('input[type="file"]');
    Object.defineProperty(input.element, 'files', { value: files, configurable: true });
    await input.trigger('change');
    await flushPromises();
  };

  it('选了文件先上传，发问时带上；不能传的当场说明', async () => {
    const { wrapper, assistant } = await mountPanel();
    mocked.uploadFile.mockResolvedValueOnce({ ...exported, id: 'f1', kind: 'UPLOAD', name: '订单.xlsx' });
    mocked.uploadFile.mockRejectedValueOnce(new Error('断网'));
    await pick(wrapper, new File(['x'], '订单.xlsx'), new File(['x'], '坏的.csv'), new File(['x'], '合同.pdf'));
    expect(mocked.uploadFile).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain('没有传上去');
    expect(document.body.textContent).toContain('合同.pdf：PDF 和图片还没有开放');
    mocked.askAssistant.mockResolvedValue({ ...answered, conversation_id: 'c1' });
    await assistant.send('合计多少？', '/');
    expect(mocked.askAssistant).toHaveBeenCalledWith({
      question: '合计多少？',
      conversation_id: undefined,
      page: '/',
      file_ids: ['f1']
    });
    expect(assistant.attachments).toEqual([]);
  });

  it('PDF 要本人同意才上传', async () => {
    const { wrapper } = await mountPanel({ reads_originals: true });
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    await pick(wrapper, new File(['x'], '合同.pdf'));
    expect(mocked.uploadFile).not.toHaveBeenCalled();
    confirm.mockResolvedValueOnce('confirm' as never);
    mocked.uploadFile.mockResolvedValueOnce(exported);
    await pick(wrapper, new File(['x'], '合同.pdf'));
    expect(mocked.uploadFile).toHaveBeenCalledWith(expect.any(File), true);
  });

  it('导出的文件可以下载', async () => {
    const { wrapper, assistant } = await mountPanel();
    assistant.conversationId = 'c1';
    assistant.turns = [{ ...answered, exports: [exported] }];
    await flushPromises();
    await wrapper.get('button[title="下载 库存.xlsx"]').trigger('click');
    expect(mocked.downloadFile).toHaveBeenCalledWith(exported);
  });

  it('没开放记忆时不显示入口', async () => {
    const on = await mountPanel();
    expect(on.wrapper.find('button[aria-label="我的智能体"]').exists()).toBe(true);
    on.wrapper.unmount();
    const off = await mountPanel({ remembers: false, reads_files: false });
    expect(off.wrapper.find('button[aria-label="我的智能体"]').exists()).toBe(false);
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
