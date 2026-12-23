import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus, { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { editSequenceLetter, fetchSequence, sequenceAction, updateSequenceValues } from '@/api/outreach';
import SequenceReview from './index.vue';
import { letterPieces, missingValues } from './letter-pieces';

const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: (name: string) => permissions.has(name) }) }));
vi.mock('@/api/outreach', async importOriginal => ({
  ...(await importOriginal<object>()),
  fetchSequence: vi.fn(),
  sequenceAction: vi.fn(),
  updateSequenceValues: vi.fn(),
  editSequenceLetter: vi.fn()
}));

const values = {
  brand: 'Sample Garden',
  product_category: 'folding chairs',
  buyer_need: '',
  custom_paragraph: '',
  review_paragraph: ''
};

const letter = (step: number) => ({
  id: `d${step}`,
  step_number: step,
  day_offset: step === 1 ? 0 : 3,
  subject: `Subject ${step}`,
  body: `Hi, Sample Garden sells folding chairs. Letter ${step}.`,
  emphasis: [],
  subject_zh: `标题 ${step}`,
  body_zh: `中文 ${step}`,
  subject_local: '',
  body_local: '',
  message_status: '',
  message_status_label: '',
  sent_at: null
});

const sequence = (changes: object = {}, generation: object = {}) => ({
  id: 's1',
  company_name: '样例公司',
  contact_id: 'c1',
  contact_name: 'Anna',
  to_email: 'anna@example.com',
  language_code: 'en',
  status: 'PENDING_REVIEW',
  status_label: '待审核',
  stop_reason: '',
  local_language: '',
  local_language_label: '',
  send_english: true,
  drafts: [letter(1), letter(2)],
  generation: {
    values,
    values_zh: { product_category: '折叠椅' },
    evidence_refs: { product_category: ['E1'] },
    variant: 'STANDARD',
    issues: ['buyer_need 找不到依据，已去掉'],
    warnings: [],
    needs_attention: true,
    notes_zh: '',
    edited_by_reviewer: [],
    ...generation
  },
  research: null,
  evidence: [{ ref: 'E1', source: '官网', url: 'data:text/html,hi', text: 'We sell folding chairs' }],
  mailbox: 'sales@example.test',
  reply_to: '',
  template_version: 'v1',
  reviewed_by_name: '',
  reviewed_at: null,
  ai_check: null,
  ...changes
});

const conflict = () => new Error('数据已被其他人修改，请刷新后重试。');
let wrapper: VueWrapper;

async function open(data: object = sequence()) {
  vi.mocked(fetchSequence).mockResolvedValue({ data, etag: '"v1"' } as never);
  const blank = { render: () => null };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/outreach/sequences', name: 'outreach-sequences', component: blank },
      { path: '/outreach/sequences/:id', name: 'outreach-sequence-review', component: blank }
    ]
  });
  await router.push('/outreach/sequences/s1');
  wrapper = mount(SequenceReview, { attachTo: document.body, global: { plugins: [router, ElementPlus] } });
  await flushPromises();
}

const button = (text: string) => wrapper.findAll('button').find(item => item.text() === text);
const press = async (text: string) => {
  await button(text)!.trigger('click');
  await flushPromises();
};
const valueInput = (label: string) => wrapper.find(`input[aria-label="${label}"]`);

beforeEach(() => {
  vi.clearAllMocks();
  permissions.clear();
  permissions.add('outreach.view_sequence').add('outreach.change_sequence');
});
afterEach(() => {
  wrapper?.unmount();
  vi.restoreAllMocks();
});

describe('开发信审核', () => {
  it('没有查看权限时不读取；没有审核权限时看不到任何提交按钮', async () => {
    permissions.clear();
    await open();
    expect(fetchSequence).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain('当前账号无权查看开发信');
    wrapper.unmount();

    permissions.add('outreach.view_sequence');
    await open();
    for (const text of ['通过并排队', '放弃', '保存修改', '修改这封', 'AI 检查', '停止发送']) {
      expect(button(text), text).toBeUndefined();
    }
    expect(valueInput('对方品牌').attributes('disabled')).toBeDefined();
  });

  it('列出还没填的内容、AI 提出的问题，并在原文里标出填进去的内容', async () => {
    await open();
    const notes = wrapper.find('[data-testid="review-notes"]').text();
    expect(notes).toContain('需要特别留意');
    expect(notes).toContain('「对方的需求」找不到依据，已去掉');
    const missing = wrapper.find('[data-testid="missing-values"]').text();
    for (const text of ['对方的需求', '定制段落', '差评段落', '整段去掉']) expect(missing).toContain(text);
    expect(missing).not.toContain('对方品牌');

    const original = wrapper.find('[data-testid="letter-original"]');
    expect(original.find('pre').element.textContent).toBe(letter(1).body);
    expect(original.findAll('mark.is-filled').map(item => item.text())).toEqual(['Sample Garden', 'folding chairs']);
  });

  it('资料里的网址不是网页地址时不做成链接', async () => {
    await open();
    expect(wrapper.find('.evidence a').exists()).toBe(false);
  });

  it('通过要先确认，取消不提交，确认后带版本号提交并换成新状态', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    await open();
    await press('通过并排队');
    expect(confirm.mock.calls[0][0]).toContain('通过后 2 封信（英文版）会按发送日排进队列');
    expect(sequenceAction).not.toHaveBeenCalled();

    confirm.mockResolvedValueOnce('confirm' as never);
    vi.mocked(sequenceAction).mockResolvedValue({
      data: sequence({ status: 'ACTIVE', status_label: '发送中' }),
      etag: '"v2"'
    } as never);
    await press('通过并排队');
    expect(sequenceAction).toHaveBeenCalledTimes(1);
    expect(sequenceAction).toHaveBeenCalledWith('s1', 'approve', '"v1"');
    expect(button('通过并排队')).toBeUndefined();
    expect(button('停止发送')).toBeDefined();
  });

  it('确认文字写明实际发出的语言', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValue('cancel');
    await open(sequence({ local_language: 'de', local_language_label: '德语', send_english: false }));
    await press('通过并排队');
    expect(confirm.mock.calls[0][0]).toContain('（德语版）');
  });

  it('有没保存的填空或正在改信时不能通过', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm');
    await open();
    await valueInput('对方品牌').setValue('Other Brand');
    await press('通过并排队');
    expect(wrapper.find('[data-testid="save-error"]').text()).toContain('有修改还没保存');

    await press('撤销修改');
    await press('修改这封');
    await press('通过并排队');
    expect(wrapper.find('[data-testid="save-error"]').text()).toContain('第 1 封还在修改');
    expect(confirm).not.toHaveBeenCalled();
    expect(sequenceAction).not.toHaveBeenCalled();
  });

  it('通过失败时原因留在页面上，仍可再次审核', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
    vi.mocked(sequenceAction).mockRejectedValue(conflict());
    await open();
    await press('通过并排队');
    expect(wrapper.find('[data-testid="save-error"]').text()).toContain('数据已被其他人修改');
    expect(button('通过并排队')!.attributes('disabled')).toBeUndefined();
  });

  it('保存填空提交全部五项和版本；会覆盖人工改过的信时先确认', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    vi.mocked(updateSequenceValues).mockResolvedValue({ data: sequence(), etag: '"v2"' } as never);
    await open(sequence({}, { edited_letters: [2] }));
    await valueInput('对方品牌').setValue('Other Brand');
    await press('保存修改');
    expect(confirm.mock.calls[0][0]).toContain('第 2 封是你直接改过的');
    expect(updateSequenceValues).not.toHaveBeenCalled();

    confirm.mockResolvedValueOnce('confirm' as never);
    await press('保存修改');
    expect(updateSequenceValues).toHaveBeenCalledWith(
      's1',
      { ...values, brand: 'Other Brand', variant: 'STANDARD' },
      '"v1"'
    );
  });

  it('保存单封信时，没保存的填空还留着；保存失败继续编辑', async () => {
    await open();
    await press('修改这封');
    await valueInput('对方品牌').setValue('Other Brand');
    const subject = wrapper.find('[data-testid="letter-form"] input');
    await subject.setValue('New subject');
    vi.mocked(editSequenceLetter).mockRejectedValueOnce(conflict());
    await press('保存这封');
    expect(editSequenceLetter).toHaveBeenCalledWith('s1', 1, { subject: 'New subject', body: letter(1).body }, '"v1"');
    expect(wrapper.find('[data-testid="letter-form"]').exists()).toBe(true);

    vi.mocked(editSequenceLetter).mockResolvedValueOnce({ data: sequence(), etag: '"v2"' } as never);
    await press('保存这封');
    expect(wrapper.find('[data-testid="letter-form"]').exists()).toBe(false);
    expect((valueInput('对方品牌').element as HTMLInputElement).value).toBe('Other Brand');
  });

  it('停止和放弃带上原因，取消时不提交', async () => {
    const prompt = vi.spyOn(ElMessageBox, 'prompt').mockRejectedValueOnce('cancel');
    vi.mocked(sequenceAction).mockResolvedValue({ data: sequence(), etag: '"v2"' } as never);
    await open(sequence({ status: 'ACTIVE' }));
    await press('停止发送');
    expect(sequenceAction).not.toHaveBeenCalled();
    prompt.mockResolvedValue({ value: '客户来电', action: 'confirm' } as never);
    await press('停止发送');
    expect(sequenceAction).toHaveBeenLastCalledWith('s1', 'stop', '"v1"', { note: '客户来电' });
    await press('放弃');
    expect(sequenceAction).toHaveBeenLastCalledWith('s1', 'discard', '"v2"', { note: '客户来电' });
  });
});

describe('原文里的标记', () => {
  it('重点句和填进去的内容可以重叠，拼起来和正文一字不差', () => {
    const body = 'Hi Sun,\nWe make folding chairs for Sunday.';
    const pieces = letterPieces(body, ['We make folding chairs for Sunday.'], ['Sun', 'folding', 'folding chairs', '']);
    expect(pieces.map(piece => piece.text).join('')).toBe(body);
    expect(pieces.filter(piece => piece.filled).map(piece => piece.text)).toEqual(['Sun', 'folding chairs']);
    expect(pieces.find(piece => piece.text === 'folding chairs')).toMatchObject({ mark: true, filled: true });
  });

  it('询问版不提品类和需求，空着不算缺', () => {
    const empty = { values: {}, variant: 'EXPLORATORY' as const };
    expect(missingValues(empty).map(item => item.name)).toEqual(['brand', 'custom_paragraph', 'review_paragraph']);
    expect(missingValues({ ...empty, variant: 'STANDARD' })).toHaveLength(5);
  });
});
