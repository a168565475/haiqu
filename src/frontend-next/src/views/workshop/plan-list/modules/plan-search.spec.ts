import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElAutocomplete } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchPlanTaskOptions } from '@/api/productionScheduling';
import PlanSearch from './plan-search.vue';

vi.mock('@/api/productionScheduling', () => ({ fetchPlanTaskOptions: vi.fn() }));
const options = [
  { id: 't1', task_number: 'HT-01', product_names: ['折叠椅'], colors: ['红色', '蓝色'] },
  { id: 't2', task_number: 'HT-02', product_names: ['躺椅'], colors: [] }
];
let wrapper: VueWrapper;

async function suggestions(text: string) {
  const show = vi.fn();
  const { fetchSuggestions } = wrapper.findComponent(ElAutocomplete).props() as unknown as {
    fetchSuggestions: (query: string, show: (items: object[]) => void) => void;
  };
  fetchSuggestions(text, show);
  await flushPromises();
  return show;
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(fetchPlanTaskOptions).mockResolvedValue(options);
  wrapper = mount(PlanSearch, {
    props: {
      modelValue: '',
      'onUpdate:modelValue': (modelValue: string) => wrapper.setProps({ modelValue }),
      conditions: { category: 'METAL' }
    },
    attachTo: document.body,
    global: { plugins: [ElementPlus] }
  });
});
afterEach(() => wrapper.unmount());

describe('作业计划搜索', () => {
  it('点开列出本车间任务单和产品颜色，点中直接查询', async () => {
    await wrapper.get('input').trigger('focus');
    await vi.waitFor(() => expect(document.querySelectorAll('.plan-search-popper li')).toHaveLength(2));
    expect(fetchPlanTaskOptions).toHaveBeenLastCalledWith(
      { category: 'METAL', search: undefined },
      expect.any(AbortSignal)
    );
    const first = document.querySelector<HTMLElement>('.plan-search-popper li')!;
    expect(first.textContent).toContain('HT-01');
    expect(first.textContent).toContain('折叠椅 · 红色、蓝色');
    first.click();
    await flushPromises();
    expect(wrapper.props()).toMatchObject({ modelValue: 'HT-01' });
    expect(wrapper.emitted('search')).toHaveLength(1);
    // 再点开时列出全部，方便换一单
    await suggestions('HT-01');
    expect(fetchPlanTaskOptions).toHaveBeenLastCalledWith(
      { category: 'METAL', search: undefined },
      expect.any(AbortSignal)
    );
  });

  it('输入内容按内容匹配，取不到时给空列表', async () => {
    await suggestions(' 躺椅 ');
    expect(fetchPlanTaskOptions).toHaveBeenLastCalledWith(
      { category: 'METAL', search: '躺椅' },
      expect.any(AbortSignal)
    );
    vi.mocked(fetchPlanTaskOptions).mockRejectedValueOnce(new Error('失败'));
    expect(await suggestions('椅')).toHaveBeenCalledWith([]);
  });

  it('回车按输入内容查询，输入法选词的回车不查询', async () => {
    await wrapper.get('input').setValue('红色');
    await wrapper.get('input').trigger('keydown', { key: 'Enter', isComposing: true });
    expect(wrapper.emitted('search')).toBeUndefined();
    await wrapper.get('input').trigger('keydown', { key: 'Enter' });
    expect(wrapper.emitted('search')).toHaveLength(1);
  });
});
