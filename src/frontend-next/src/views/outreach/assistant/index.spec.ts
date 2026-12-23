import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessage } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  askAssistant,
  fetchAssistantMeta,
  fetchAssistantMethod,
  fetchAssistantMethods,
  fetchAssistantThread,
  fetchAssistantThreads,
  fetchInboundMail,
  fetchLeadCompany,
  followUpAssistant,
  uploadAssistantFile
} from '@/api/outreach';
import { button, mountListPage } from '@/test/list-page';
import Assistant from './index.vue';

const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ hasPermission: (name: string) => permissions.has(name) })
}));
vi.mock('@/api/outreach', () => {
  const names = [
    'askAssistant',
    'fetchAssistantMeta',
    'fetchAssistantMethod',
    'fetchAssistantMethods',
    'fetchAssistantThread',
    'fetchAssistantThreads',
    'fetchAssistantWebsites',
    'fetchInboundMail',
    'fetchLeadCompanies',
    'fetchLeadCompany',
    'followUpAssistant',
    'uploadAssistantFile'
  ];
  return {
    ...Object.fromEntries(names.map(name => [name, vi.fn()])),
    outreachErrorMessage: (error: Error) => error.message
  };
});

const message = (values: object = {}) => ({
  id: 'q1',
  question: '值得开发吗',
  attachment: '',
  use_web: true,
  status: 'DONE',
  status_label: '完成',
  result: { conclusion: '值得开发' },
  methods: [],
  kb_refs: [],
  sources: [],
  error: '',
  created_at: '2026-12-01T01:00:00Z',
  files: [],
  ...values
});
const thread = (id: string, values: object = {}) =>
  ({
    id,
    scenario: 'research',
    title: `对话${id}`,
    company_id: null,
    company_name: '',
    last_status: 'DONE',
    created_at: '2026-12-01T01:00:00Z',
    updated_at: '2026-12-01T01:00:00Z',
    messages: [message(values)]
  }) as never;

let wrapper: VueWrapper;
const open = async (url = '/list') => {
  const page = await mountListPage(Assistant, url, ['outreach-companies']);
  wrapper = page.wrapper;
  return page;
};
const textarea = (label: string) => wrapper.find<HTMLTextAreaElement>(`textarea[aria-label="${label}"]`);
async function click(text: string) {
  await button(wrapper, text).trigger('click');
  await flushPromises();
}
async function pickFiles(files: File[]) {
  const input = wrapper.find<HTMLInputElement>('input[type="file"]');
  Object.defineProperty(input.element, 'files', { value: files, configurable: true });
  await input.trigger('change');
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  permissions.clear();
  permissions.add('outreach.view_assistantthread').add('outreach.add_assistantthread');
  vi.mocked(fetchAssistantMeta).mockResolvedValue({
    scenarios: [
      { id: 'research', title: '深度背调', group: '客户开发', web: true, company: true },
      { id: 'inquiry', title: '来信回复', group: '邮件', web: false, company: false }
    ],
    scenario_groups: ['客户开发', '邮件'],
    method_groups: [{ code: 'A', name: '报价', count: 1 }],
    method_total: 2
  });
  vi.mocked(fetchAssistantThreads).mockResolvedValue([thread('t1'), thread('t2')]);
  vi.mocked(fetchAssistantThread).mockImplementation(async id => thread(id));
  Element.prototype.scrollTo = vi.fn() as never;
  URL.createObjectURL = vi.fn(() => 'blob:test');
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe('业务助手', () => {
  it('没有查看权限不请求；只有查看权限不能提问', async () => {
    permissions.clear();
    await open();
    expect(wrapper.text()).toContain('当前账号无权使用业务助手');
    expect(fetchAssistantMeta).not.toHaveBeenCalled();
    wrapper.unmount();
    permissions.add('outreach.view_assistantthread');
    await open('/list?thread=t1');
    expect(wrapper.text()).toContain('值得开发');
    const labels = wrapper.findAll('button').map(item => item.text());
    for (const name of ['新对话', '提问', '发送']) expect(labels).not.toContain(name);
  });

  it('什么都没填不提交；提交后转到这段对话', async () => {
    const warning = vi.spyOn(ElMessage, 'warning');
    vi.mocked(askAssistant).mockResolvedValue(thread('t9'));
    const { router } = await open();
    await click('提问');
    expect(warning).toHaveBeenCalledWith('请写问题、粘贴资料或选一家公司');
    expect(askAssistant).not.toHaveBeenCalled();
    await textarea('问题').setValue('值得开发吗');
    await click('提问');
    expect(askAssistant).toHaveBeenCalledWith({
      scenario: 'research',
      question: '值得开发吗',
      attachment: '',
      company_id: null,
      use_web: true,
      file_ids: []
    });
    expect(router.currentRoute.value.query).toEqual({ thread: 't9' });
    expect(wrapper.text()).toContain('对话t9');
    expect(fetchAssistantThread).not.toHaveBeenCalled();
  });

  it('提问失败时原因留在页面上，写好的问题不丢', async () => {
    vi.mocked(askAssistant).mockRejectedValue(new Error('今天的次数用完了'));
    await open();
    await textarea('问题').setValue('值得开发吗');
    await click('提问');
    expect(wrapper.find('.el-alert').text()).toContain('今天的次数用完了');
    expect(textarea('问题').element.value).toBe('值得开发吗');
  });

  it('从来信“回复建议”进来，带上原信、客户和问题；换一封信不混内容', async () => {
    const mail = (name: string, companyId: string | null) =>
      ({
        data: {
          from_name: name,
          from_address: 'buyer@sample.test',
          subject: 'Price',
          text_body: `Hello from ${name}`,
          company_id: companyId,
          company_name: '虚构公司'
        }
      }) as never;
    vi.mocked(fetchInboundMail).mockResolvedValueOnce(mail('甲', 'c1')).mockResolvedValueOnce(mail('乙', null));
    vi.mocked(askAssistant).mockResolvedValue(thread('t9'));
    const { router } = await open('/list?inbound=m1');
    expect(textarea('客户来信或资料').element.value).toBe(
      'From: 甲 <buyer@sample.test>\nSubject: Price\n\nHello from 甲'
    );
    await router.push('/list?inbound=m2');
    await flushPromises();
    await click('提问');
    expect(askAssistant).toHaveBeenCalledWith({
      scenario: 'inquiry',
      question: '这封来信怎么回？',
      attachment: 'From: 乙 <buyer@sample.test>\nSubject: Price\n\nHello from 乙',
      company_id: null,
      use_web: false,
      file_ids: []
    });
  });

  it('从客户“AI 背调”进来，关联这家公司就能直接提问', async () => {
    vi.mocked(fetchLeadCompany).mockResolvedValue({ id: 'c1', name: '虚构公司' } as never);
    vi.mocked(askAssistant).mockResolvedValue(thread('t9'));
    await open('/list?scenario=research&company=c1');
    await click('提问');
    expect(askAssistant).toHaveBeenCalledWith(expect.objectContaining({ scenario: 'research', company_id: 'c1' }));
  });

  it('连续点两段对话，只显示最后点的', async () => {
    let finish: (value: never) => void = () => {};
    vi.mocked(fetchAssistantThread).mockImplementationOnce(
      () =>
        new Promise(resolve => {
          finish = resolve;
        })
    );
    const { router } = await open();
    await click('对话t1');
    await click('对话t2');
    finish(thread('t1'));
    await flushPromises();
    expect(wrapper.find('main h2').text()).toBe('对话t2');
    await click('新对话');
    expect(router.currentRoute.value.query).toEqual({});
    expect(wrapper.text()).toContain('1. 选要做的事');
  });

  it('回答中每 3 秒刷新，答完停止，不打断正在看的方法库', async () => {
    vi.mocked(fetchAssistantThread).mockResolvedValueOnce(thread('t1', { status: 'RUNNING', status_label: '回答中' }));
    vi.mocked(fetchAssistantMethods).mockResolvedValue([
      { id: 'A-01', title: '报价方法', group: 'A', group_name: '报价' }
    ]);
    vi.useFakeTimers();
    await open('/list?thread=t1');
    expect(button(wrapper, '发送').attributes('disabled')).toBeDefined();
    await wrapper.findAll('.el-radio-button input')[1].setValue(true);
    await vi.advanceTimersByTimeAsync(3000);
    expect(fetchAssistantThread).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain('报价方法');
    await vi.advanceTimersByTimeAsync(9000);
    expect(fetchAssistantThread).toHaveBeenCalledTimes(2);
  });

  it('没答完的问题点“重新提问”，内容填回继续问', async () => {
    vi.mocked(fetchAssistantThread).mockResolvedValue(
      thread('t1', { status: 'FAILED', error: '超时', attachment: '客户原话' })
    );
    vi.mocked(followUpAssistant).mockResolvedValue(thread('t1'));
    await open('/list?thread=t1');
    expect(wrapper.text()).toContain('超时');
    await click('重新提问');
    await click('发送');
    expect(followUpAssistant).toHaveBeenCalledWith('t1', {
      question: '值得开发吗',
      attachment: '客户原话',
      use_web: true,
      file_ids: []
    });
  });

  it('上传：截图作为文件提交，Word 转成的文字接进资料，超过 10 MB 不传', async () => {
    const warning = vi.spyOn(ElMessage, 'warning');
    vi.mocked(uploadAssistantFile)
      .mockResolvedValueOnce({ kind: 'image', id: 'f1', filename: 'a.png', size: 10 })
      .mockResolvedValueOnce({ kind: 'text', filename: 'b.docx', text: '订单内容', characters: 4, truncated: false });
    vi.mocked(askAssistant).mockResolvedValue(thread('t9'));
    await open();
    const large = new File(['x'], '大.pdf');
    Object.defineProperty(large, 'size', { value: 11 * 1024 * 1024 });
    await pickFiles([large, new File(['x'], 'a.png'), new File(['x'], 'b.docx')]);
    expect(warning).toHaveBeenCalledWith('大.pdf 超过 10 MB');
    expect(uploadAssistantFile).toHaveBeenCalledTimes(2);
    await click('提问');
    expect(askAssistant).toHaveBeenCalledWith(
      expect.objectContaining({ attachment: '【b.docx】\n订单内容', file_ids: ['f1'] })
    );
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:test');
  });

  it('方法库读取失败可以重试，点开看方法内容', async () => {
    vi.mocked(fetchAssistantMethods)
      .mockRejectedValueOnce(new Error('网络连接异常'))
      .mockResolvedValue([{ id: 'A-01', title: '报价方法', group: 'A', group_name: '报价' }]);
    vi.mocked(fetchAssistantMethod).mockResolvedValue({
      id: 'A-01',
      title: '报价方法',
      group: 'A',
      group_name: '报价',
      content: '## 步骤'
    });
    await open();
    await wrapper.findAll('.el-radio-button input')[1].setValue(true);
    await flushPromises();
    expect(wrapper.find('.el-alert').text()).toContain('网络连接异常');
    await click('重试');
    await wrapper.find('.method').trigger('click');
    await flushPromises();
    expect(document.body.querySelector('[role="dialog"]')?.textContent).toContain('步骤');
  });
});
