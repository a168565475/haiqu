import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus, { ElMessageBox } from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import Settings from './index.vue';
import { newTemplate } from './new-template';

vi.mock('@/api/businessPurchasing');
vi.mock('@/hooks/use-unsaved-changes', () => ({ useUnsavedChanges: vi.fn() }));

const phrase = (id: string, kind: string, text: string, label = '') => ({
  id,
  kind,
  label,
  text,
  used_count: 2,
  is_default: id === 'a'
});
const settings = {
  buyers: [{ id: 'b1', full_name: '甲公司', short_name: '甲', return_address: '', is_disabled: false }],
  template: { id: 't1', version_number: 3, created_at: '', content: newTemplate() },
  aliases: [{ employee_id: 'e1', name: '业务甲', alias: 'YJ' }],
  approvers: { steps: [['e1'], ['e2']], payers: ['e3'] },
  reviewers: [],
  everyone: [
    { id: 'e1', name: '会计', pinyin: 'kj' },
    { id: 'e2', name: '老板', pinyin: 'lb' },
    { id: 'e3', name: '出纳', pinyin: 'cn' }
  ],
  dingtalk: false,
  phrases: [phrase('a', 'PACKING', '五层纸箱'), phrase('b', 'PACKING', '全盖纸箱'), phrase('c', 'SPEC', '600D', '布料')]
};

async function open() {
  const wrapper = mount(Settings, { attachTo: document.body, global: { plugins: [ElementPlus] } });
  await flushPromises();
  const click = async (selector: string, text: string) => {
    await wrapper
      .findAll(selector)
      .find(item => item.text() === text)!
      .trigger('click');
    await flushPromises();
  };
  return { wrapper, click };
}

beforeEach(() => {
  vi.clearAllMocks();
  setActivePinia(createPinia());
  vi.mocked(api.fetchBizSettings).mockResolvedValue(structuredClone(settings) as never);
  vi.mocked(api.fetchBizOptions).mockResolvedValue({
    employees: [],
    payment_terms: [{ value: 'FULL_MONTHLY', label: '全款月结' }]
  } as never);
});

describe('采购设置', () => {
  it('付款一步一步批：能加一步、去掉一步；没走钉钉的不给设置', async () => {
    const { wrapper, click } = await open();
    expect(wrapper.text()).not.toContain('钉钉审批');
    await click('.el-tabs__item', '审批人');
    expect(wrapper.text()).toContain('第 2 步');
    await click('button', '加一步');
    expect(wrapper.text()).toContain('第 3 步');
    await wrapper
      .findAll('button')
      .filter(item => item.text() === '去掉')[0]
      .trigger('click');
    await click('button', '保存');
    expect(api.saveApprovers).toHaveBeenCalledWith({ steps: [['e2'], []], payers: ['e3'] });
  });

  it('点标签切换，一次只显示一块', async () => {
    const { wrapper, click } = await open();
    expect(wrapper.text()).toContain('全盖纸箱');
    await click('.el-tabs__item', '付款方式');
    expect(wrapper.text()).toContain('全款月结');
    expect(wrapper.text()).not.toContain('全盖纸箱');
    await click('.el-tabs__item', '购货单位');
    expect(wrapper.text()).toContain('甲公司');
  });

  it('改了条款切走再回来还在，保存时一起存', async () => {
    const { wrapper, click } = await open();
    await click('.el-tabs__item', '合同条款');
    await wrapper.find('textarea[aria-label="寄回说明"]').setValue('寄到{寄回地址}');
    await click('.el-tabs__item', '付款方式');
    await wrapper.find('textarea[aria-label="全款月结 含税"]').setValue('月结');
    vi.mocked(api.saveTemplate).mockImplementation(async content => ({
      ...settings.template,
      version_number: 4,
      content
    }));
    await click('button', '保存');
    const [content, base] = vi.mocked(api.saveTemplate).mock.calls[0];
    expect([content.footer, content.payment_sentences.FULL_MONTHLY.taxed, base]).toEqual(['寄到{寄回地址}', '月结', 3]);
  });

  it('常用内容：换默认、删除', async () => {
    const { wrapper, click } = await open();
    await wrapper.find('input[aria-label="默认用：全盖纸箱"], [aria-label="默认用：全盖纸箱"] input').setValue(true);
    await flushPromises();
    expect(api.savePhrase).toHaveBeenCalledWith('b', {
      kind: 'PACKING',
      label: '',
      text: '全盖纸箱',
      is_default: true
    });
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
    await click('button', '删除');
    expect(api.deletePhrase).toHaveBeenCalledWith('a');
  });
});
