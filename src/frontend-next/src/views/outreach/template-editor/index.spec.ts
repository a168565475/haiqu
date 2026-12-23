import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus, { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import {
  fetchTemplateSet,
  saveTemplateLetter,
  templateSetAction,
  translateTemplateLetter,
  updateTemplateSet
} from '@/api/outreach';
import TemplateEditor from './index.vue';

const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: (name: string) => permissions.has(name) }) }));
vi.mock('@/api/outreach', async importOriginal => ({
  ...(await importOriginal<object>()),
  fetchTemplateSet: vi.fn(),
  fetchTemplateOptions: vi.fn(async () => ({
    placeholders: [
      { name: 'brand', label: '对方品牌', filled_by: 'ai', example: 'Sample Garden', evidence_required: false }
    ]
  })),
  saveTemplateLetter: vi.fn(),
  updateTemplateSet: vi.fn(),
  templateSetAction: vi.fn(),
  translateTemplateLetter: vi.fn()
}));

const letter = (step: number, language = 'en') => ({
  id: `${language}${step}`,
  step_number: step,
  language_code: language,
  variant: 'STANDARD',
  subject: `Subject ${step}`,
  body: `Body ${step} {{brand}}`,
  emphasis: []
});
const template = (changes: object = {}) => ({
  id: 't1',
  version: 'v1',
  name: '五封开发信',
  day_offsets: [0, 3],
  notes: '',
  status: 'DRAFT',
  is_sample: false,
  approved_at: null,
  approved_by_name: '',
  letters: [letter(1), letter(2)],
  issues: [],
  ...changes
});

let wrapper: VueWrapper;
async function open(data: object = template()) {
  vi.mocked(fetchTemplateSet).mockResolvedValue({ data, etag: '"v1"' } as never);
  const component = { render: () => null };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/outreach/templates', name: 'outreach-templates', component },
      { path: '/outreach/templates/:id', name: 'outreach-template-editor', component }
    ]
  });
  await router.push('/outreach/templates/t1');
  wrapper = mount(TemplateEditor, { attachTo: document.body, global: { plugins: [router, ElementPlus] } });
  await flushPromises();
}
const button = (text: string) => wrapper.findAll('button').find(item => item.text() === text);
const press = async (text: string) => {
  await button(text)!.trigger('click');
  await flushPromises();
};
const subject = () => wrapper.find<HTMLInputElement>('input[maxlength="250"]');

beforeEach(() => {
  vi.clearAllMocks();
  permissions.clear();
  for (const name of ['view', 'change', 'approve', 'add']) permissions.add(`outreach.${name}_templateset`);
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
});

it('按钮跟着权限和状态走；审定后内容锁定', async () => {
  await open(template({ issues: [{ level: 'error', message: '缺少退订说明', step_number: null }] }));
  expect(button('审定')!.attributes('disabled')).toBeDefined();
  wrapper.unmount();

  await open(template({ status: 'APPROVED', approved_at: '2026-12-10T01:00:00Z' }));
  expect(button('启用')).toBeDefined();
  expect(button('保存这封')).toBeUndefined();
  expect(subject().element.disabled).toBe(true);
  wrapper.unmount();

  permissions.delete('outreach.approve_templateset');
  permissions.delete('outreach.add_templateset');
  await open();
  expect(button('审定')).toBeUndefined();
  expect(button('复制为新版本')).toBeUndefined();
});

it('保存这封：提交完整内容和版本号，失败时保留改动并显示原因', async () => {
  await open();
  await subject().setValue('New subject');
  vi.mocked(saveTemplateLetter).mockRejectedValueOnce(new Error('不认识的填空'));
  await press('保存这封');
  expect(saveTemplateLetter).toHaveBeenCalledWith(
    't1',
    {
      step_number: 1,
      language_code: 'en',
      variant: 'STANDARD',
      subject: 'New subject',
      body: 'Body 1 {{brand}}',
      emphasis: []
    },
    '"v1"'
  );
  expect(wrapper.find('[data-testid="save-error"]').text()).toContain('没保存：不认识的填空');
  expect(subject().element.value).toBe('New subject');
});

it('有没保存的修改时，换一封要先确认，也不能审定', async () => {
  const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
  await open();
  await subject().setValue('New subject');
  await press('审定');
  expect(confirm).not.toHaveBeenCalled();
  expect(templateSetAction).not.toHaveBeenCalled();

  await press('撤销修改');
  const days = wrapper.findAll('input').find(item => item.element.value === '0, 3')!;
  await days.setValue('0, 5');
  await press('审定');
  expect(confirm).not.toHaveBeenCalled();
  expect(templateSetAction).not.toHaveBeenCalled();

  await subject().setValue('New subject');
  const second = wrapper.findAll('button.step')[1];
  await second.trigger('click');
  await flushPromises();
  expect(subject().element.value).toBe('New subject');
  confirm.mockResolvedValueOnce('confirm' as never);
  await second.trigger('click');
  await flushPromises();
  expect(subject().element.value).toBe('Subject 2');
});

it('审定、启用都要确认后带版本号提交', async () => {
  const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
  await open();
  await press('审定');
  expect(templateSetAction).not.toHaveBeenCalled();
  confirm.mockResolvedValue('confirm' as never);
  vi.mocked(templateSetAction).mockResolvedValue({
    data: template({ status: 'APPROVED', approved_at: '2026-12-10T01:00:00Z' }),
    etag: '"v2"'
  } as never);
  await press('审定');
  expect(templateSetAction).toHaveBeenLastCalledWith('t1', 'approve', '"v1"');
  await press('启用');
  expect(templateSetAction).toHaveBeenLastCalledWith('t1', 'activate', '"v2"');
});

it('AI 翻译一封接一封，每封用上一封返回的版本号；失败的列出来', async () => {
  vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
  await open(template({ letters: [letter(2), letter(1), letter(1, 'de')] }));
  await wrapper.find('input[type="radio"][value="de"]').setValue(true);
  await flushPromises();
  vi.mocked(translateTemplateLetter)
    .mockResolvedValueOnce({ data: template(), etag: '"v2"' } as never)
    .mockRejectedValueOnce(new Error('额度用完'));
  await press('AI 翻译');
  expect(vi.mocked(translateTemplateLetter).mock.calls).toEqual([
    ['t1', { language: 'de', step_number: 1, variant: 'STANDARD' }, '"v1"'],
    ['t1', { language: 'de', step_number: 2, variant: 'STANDARD' }, '"v2"']
  ]);
  expect(wrapper.find('[data-testid="save-error"]').text()).toContain('第 2 封标准版：额度用完');
});

it('减少封数后回到第 1 封，编辑框同时换成第 1 封的内容', async () => {
  await open();
  await wrapper.findAll('button.step')[1].trigger('click');
  await flushPromises();
  expect(subject().element.value).toBe('Subject 2');
  const days = wrapper.findAll('input').find(item => item.element.value === '0, 3')!;
  await days.setValue('0');
  vi.mocked(updateTemplateSet).mockResolvedValue({
    data: template({ day_offsets: [0], letters: [letter(1)] }),
    etag: '"v2"'
  } as never);
  await press('保存设置');
  expect(updateTemplateSet).toHaveBeenCalledWith('t1', { name: '五封开发信', day_offsets: [0], notes: '' }, '"v1"');
  expect(subject().element.value).toBe('Subject 1');
});
