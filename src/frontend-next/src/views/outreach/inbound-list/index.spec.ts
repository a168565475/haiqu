import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessage, ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import {
  draftInboundReply,
  fetchInboundMail,
  fetchInboundMails,
  handleInboundMail,
  reclassifyInboundMail,
  sendInboundReply
} from '@/api/outreach';
import { mountListPage } from '@/test/list-page';
import InboundList from './index.vue';
import DetailDialog from './modules/detail-dialog.vue';
import ReplySection from './modules/reply-section.vue';

const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: (name: string) => permissions.has(name) }) }));
vi.mock('@/api/outreach', async importOriginal => ({
  ...(await importOriginal<object>()),
  fetchInboundMails: vi.fn(),
  fetchInboundSummary: vi.fn(async () => ({
    unhandled: 3,
    categories: [
      { value: 'REPLY', label: '客户回信' },
      { value: 'UNSUBSCRIBE', label: '退订' },
      { value: 'UNCLASSIFIED', label: '未分类' }
    ]
  })),
  fetchInboundMail: vi.fn(),
  draftInboundReply: vi.fn(),
  sendInboundReply: vi.fn(),
  handleInboundMail: vi.fn(),
  reclassifyInboundMail: vi.fn()
}));

const mail = (changes: object = {}) => ({
  id: 'm1',
  mailbox_address: 'sales@example.test',
  from_address: 'anna@example.com',
  from_name: 'Anna',
  subject: 'Catalogue',
  received_at: '2026-12-10T01:00:00Z',
  category: 'REPLY',
  category_label: '客户回信',
  classified_by: 'AI',
  classify_reason: '',
  company_name: '',
  contact_name: '',
  counterpart_email: '',
  handled: false,
  text_body: 'Please send a catalogue.',
  attachment_names: [],
  bounce_status: '',
  bounce_diagnostic: '',
  reply_subject: 'Re: Catalogue',
  reply_body: 'Hello Anna',
  reply_check_zh: [],
  reply_sent: null,
  can_reply: true,
  ...changes
});

let wrapper: VueWrapper;
const view = () => document.querySelector<HTMLElement>('.app-window-dialog')!;
const dialogButton = (text: string) =>
  [...view().querySelectorAll('button')].find(item => item.textContent?.trim() === text);
const press = async (text: string) => {
  dialogButton(text)!.click();
  await flushPromises();
};

async function openMail(changes: object = {}, url = '/list') {
  vi.mocked(fetchInboundMail).mockResolvedValue({ data: mail(changes), etag: '"v1"' } as never);
  wrapper = (await mountListPage(InboundList, url, ['outreach-assistant'])).wrapper;
  await wrapper.find('[data-action="detail"]').trigger('click');
  await flushPromises();
}

beforeEach(() => {
  vi.clearAllMocks();
  permissions.clear();
  permissions.add('outreach.view_inboundlink').add('outreach.change_inboundlink');
  vi.mocked(fetchInboundMails).mockResolvedValue({ data: [mail()], meta: { total: 1, total_pages: 1 } } as never);
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
});

it('默认只看待处理；工作台带来的“有兴趣”筛选可以单独去掉', async () => {
  await openMail({}, '/list?ai_label=INTERESTED');
  expect(vi.mocked(fetchInboundMails).mock.lastCall![0]).toMatchObject({ handled: 'false', ai_label: 'INTERESTED' });
  expect(wrapper.find('[data-testid="unhandled"]').text()).toBe('3 封待处理');
  await wrapper.find('.el-tag__close').trigger('click');
  await flushPromises();
  expect(vi.mocked(fetchInboundMails).mock.lastCall![0]).toMatchObject({ handled: 'false', ai_label: undefined });
});

it('回信要人工确认后才提交，失败原因留在窗口里', async () => {
  const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
  await openMail();
  await press('发送');
  expect(confirm.mock.calls[0][0]).toBe('用 sales@example.test 发给 anna@example.com？发出后不能撤回。');
  expect(sendInboundReply).not.toHaveBeenCalled();

  confirm.mockResolvedValue('confirm' as never);
  vi.mocked(sendInboundReply).mockRejectedValueOnce(new Error('对方已退订'));
  await press('发送');
  expect(view().textContent).toContain('对方已退订');

  vi.mocked(sendInboundReply).mockResolvedValueOnce({
    data: mail({ reply_sent: { status: 'QUEUED', status_label: '排队中', sent_at: null, error: '' } }),
    etag: '"v2"'
  } as never);
  await press('发送');
  expect(sendInboundReply).toHaveBeenLastCalledWith('m1', { subject: 'Re: Catalogue', body: 'Hello Anna' });
  expect(dialogButton('发送')).toBeUndefined();
  expect(dialogButton('重新写')).toBeUndefined();
});

it('正文还有方括号没填时不能发；邮箱没打开发信时按钮不可用', async () => {
  const confirm = vi.spyOn(ElMessageBox, 'confirm');
  const warning = vi.spyOn(ElMessage, 'warning');
  await openMail({ reply_body: 'Price is [请填写价格]' });
  await press('发送');
  expect(warning).toHaveBeenCalledWith('正文里还有方括号占位没有填');
  expect(confirm).not.toHaveBeenCalled();
  wrapper.unmount();
  await openMail({ can_reply: false });
  expect(dialogButton('发送')!.disabled).toBe(true);
});

it('让 AI 重新写会覆盖改过的内容时先确认', async () => {
  const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
  await openMail();
  wrapper.findComponent(DetailDialog).findComponent(ReplySection).vm.$emit('update:body', '我改过的');
  await flushPromises();
  await press('重新写');
  expect(confirm).toHaveBeenCalledTimes(1);
  expect(draftInboundReply).not.toHaveBeenCalled();
});

it('核对出来要改的标红，排在只是留意的前面', async () => {
  await openMail({ reply_check_zh: ['要改：起订量说到了别的产品上', '留意：核实一下'] });
  const lines = [...view().querySelectorAll('[data-testid="reply-section"] li')];
  expect(lines.map(line => line.classList.contains('text-danger'))).toEqual([true, false]);
});

it('标为处理完带版本号提交；没有修改权限时只能看', async () => {
  vi.mocked(handleInboundMail).mockResolvedValue({ data: mail({ handled: true }), etag: '"v2"' } as never);
  await openMail();
  await press('标为处理完');
  expect(handleInboundMail).toHaveBeenCalledWith('m1', true, '"v1"');
  expect(dialogButton('改回待处理')).toBeDefined();
  wrapper.unmount();

  permissions.delete('outreach.change_inboundlink');
  await openMail();
  for (const text of ['发送', '重新写', '改分类', '标为处理完']) expect(dialogButton(text), text).toBeUndefined();
});

it('改成退订前说明会加入禁止发送名单', async () => {
  const confirm = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
  vi.mocked(reclassifyInboundMail).mockResolvedValue({
    data: mail({ category: 'UNSUBSCRIBE' }),
    etag: '"v2"'
  } as never);
  await openMail();
  const select = wrapper
    .findComponent(DetailDialog)
    .findAllComponents({ name: 'ElSelect' })
    .find(item => item.props('placeholder') === '改分类为…')!;
  select.vm.$emit('update:modelValue', 'UNSUBSCRIBE');
  await flushPromises();
  await press('改分类');
  expect(confirm.mock.calls[0][0]).toContain('anna@example.com 会加入禁止发送名单');
  expect(reclassifyInboundMail).toHaveBeenCalledWith('m1', 'UNSUBSCRIBE', '"v1"');
});
