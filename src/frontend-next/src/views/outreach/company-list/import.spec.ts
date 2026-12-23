import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElMessage, ElUpload } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { importAction, updateImport, uploadImport } from '@/api/outreach';
import ImportDialog from './modules/import-dialog.vue';

vi.mock('@/api/outreach', () => ({
  uploadImport: vi.fn(),
  updateImport: vi.fn(),
  importAction: vi.fn(),
  downloadImportTemplate: vi.fn(),
  outreachErrorMessage: (error: Error) => error.message
}));

const group = {
  index: 3,
  company_name: '虚构户外公司',
  domain: 'dup.test',
  country_code: 'DE',
  row_indexes: [0],
  match_kind: 'SUSPECT',
  match_company_name: '虚构户外',
  decision: '',
  contacts_new: 1,
  contacts_existing: 0
};
const batch = {
  id: 'b1',
  file_name: '名单.xlsx',
  status: 'PREVIEW',
  status_label: '待确认',
  owner_id: '7',
  owner_name: '业务员甲',
  headers: ['公司', '邮箱'],
  mapping: { company_name: 0, email: 1 },
  decisions: { 1: 'SKIP' },
  analysis: { ready: false, missing: [], rows: [], groups: [group], counts: { rows: 2, suspect: 1, undecided: 1 } },
  fields_info: [{ value: 'email', label: '邮箱', required: false }],
  source_channel_id: null,
  source_options: [],
  result: {}
};
const versioned = (data: object, etag: string) => ({ data: { ...batch, ...data }, etag }) as never;
const ready = { analysis: { ...batch.analysis, ready: true, counts: { rows: 2, suspect: 1 } } };

let wrapper: VueWrapper;
async function open() {
  wrapper = mount(ImportDialog, {
    attachTo: document.body,
    props: { modelValue: false, owners: [{ value: '7', label: '业务员甲' }], defaultOwnerId: '7' },
    global: { plugins: [ElementPlus] }
  });
  await wrapper.setProps({ modelValue: true });
  await flushPromises();
}
const text = () => document.body.querySelector('[aria-label="导入名单"]')?.textContent ?? '';
const find = (name: string) =>
  [...document.body.querySelectorAll<HTMLButtonElement>('button')].find(item => item.textContent?.trim() === name);
async function click(name: string) {
  find(name)!.click();
  await flushPromises();
}
const file = new File(['x'], '名单.xlsx');
async function uploadFile() {
  const { onChange } = wrapper.findComponent(ElUpload).props() as { onChange: (value: { raw: File }) => void };
  onChange({ raw: file });
  await click('上传预览');
}
async function choose(label: string) {
  const radio = [...document.body.querySelectorAll('label')].find(item => item.textContent?.trim() === label);
  radio!.querySelector('input')!.click();
  await flushPromises();
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(uploadImport).mockResolvedValue(versioned({}, 'v1'));
});
afterEach(() => wrapper.unmount());

describe('导入名单', () => {
  it('没选文件不上传；默认归给自己', async () => {
    const warning = vi.spyOn(ElMessage, 'warning');
    await open();
    await click('上传预览');
    expect(warning).toHaveBeenCalledWith('请选择文件');
    expect(uploadImport).not.toHaveBeenCalled();
    await uploadFile();
    expect(uploadImport).toHaveBeenCalledWith(file, '7');
  });

  it('疑似重复没选完不能确认；选完带最新版本号确认导入', async () => {
    vi.mocked(updateImport).mockResolvedValue(versioned(ready, 'v2'));
    vi.mocked(importAction).mockResolvedValue(
      versioned({ status: 'IMPORTED', result: { companies_created: 1, contacts_created: 4 } }, 'v3')
    );
    await open();
    await uploadFile();
    expect(find('确认导入')!.disabled).toBe(true);
    expect(text()).toContain('还有 1 家疑似重复没选处理方式');

    await choose('并入已有');
    expect(updateImport).toHaveBeenCalledWith('b1', { decisions: { 1: 'SKIP', 3: 'MERGE' } }, 'v1');

    await click('确认导入');
    expect(importAction).toHaveBeenCalledWith('b1', 'confirm', 'v2');
    expect(wrapper.emitted('imported')?.[0]).toMatchObject([{ id: 'b1', status: 'IMPORTED' }]);
    expect(text()).toContain('导入完成');
  });

  it('确认失败时原因留在窗口里，预览内容还在', async () => {
    vi.mocked(uploadImport).mockResolvedValue(versioned(ready, 'v1'));
    vi.mocked(importAction).mockRejectedValue(new Error('数据已被其他人修改，请刷新后重试。'));
    await open();
    await uploadFile();
    await click('确认导入');
    expect(text()).toContain('数据已被其他人修改');
    expect(text()).toContain('虚构户外公司');
    expect(wrapper.emitted('imported')).toBeUndefined();
  });

  it('非重复公司选“导入”时按默认处理提交空值', async () => {
    const normal = { ...group, match_kind: 'NEW', decision: 'SKIP' };
    vi.mocked(uploadImport).mockResolvedValue(
      versioned({ decisions: {}, analysis: { ...ready.analysis, groups: [normal] } }, 'v1')
    );
    vi.mocked(updateImport).mockResolvedValue(versioned(ready, 'v2'));
    await open();
    await uploadFile();
    await choose('导入');
    expect(updateImport).toHaveBeenCalledWith('b1', { decisions: { 3: '' } }, 'v1');
  });

  it('放弃导入会通知后端再关窗口', async () => {
    vi.mocked(importAction).mockResolvedValue(versioned({ status: 'CANCELLED' }, 'v2'));
    await open();
    await uploadFile();
    await click('放弃导入');
    expect(importAction).toHaveBeenCalledWith('b1', 'cancel', 'v1');
    expect(wrapper.emitted('update:modelValue')?.at(-1)).toEqual([false]);
  });
});
