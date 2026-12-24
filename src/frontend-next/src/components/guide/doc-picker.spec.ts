import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { page } from '@/test/guide';
import { singleDoc } from './doc-guide';
import type { DocGuide } from './doc-guide';
import DocGuideEntry from './doc-guide-entry.vue';

const load = vi.fn();
const guide = (key: string, title: string): DocGuide<string> => ({
  key,
  title,
  question: '哪张单？',
  placeholder: '打单号',
  empty: '现在没有要办的单子。',
  note: '这里列的是等着办的。',
  load
});
const docs = () => page.findAll('[data-testid="guide-task"]');
let wrapper: VueWrapper;
async function open(guides: DocGuide<string>[]) {
  wrapper = mount(DocGuideEntry, { props: { guides }, attachTo: document.body, global: { plugins: [ElementPlus] } });
  (wrapper.vm as unknown as { start: (key: string) => void }).start(guides[0]!.key);
  await vi.waitFor(() => expect(page.find('[data-testid="guide-task-picker"]').exists()).toBe(true));
  await flushPromises();
}
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
  vi.clearAllMocks();
  vi.useRealTimers();
});

describe('选一张等着办的单子', () => {
  it('列出单子，点一下交给页面打开，并说明是哪一种引导', async () => {
    load.mockResolvedValue([singleDoc({ key: 'a', title: 'HT1', note: '车缝' }, 'value-a')]);
    await open([guide('issue', '教我发料'), guide('other', '教我别的')]);
    expect(page.text()).toContain('这里列的是等着办的。');
    await docs()[0]!.trigger('click');
    expect(wrapper.emitted('pick')).toEqual([['value-a', 'issue']]);
  });

  it('一张单有几项要办时逐个列出来选', async () => {
    const choices = ['管材', '五金'].map(label => ({ key: label, label, value: label }));
    load.mockResolvedValue([{ key: 'a', title: 'HT1', note: '', choices }]);
    await open([{ ...guide('receive', '教我收货'), choiceLabel: '送的是：' }]);
    expect(page.text()).toContain('送的是：');
    await page
      .findAll('button')
      .find(button => button.text() === '五金')!
      .trigger('click');
    expect(wrapper.emitted('pick')).toEqual([['五金', 'receive']]);
  });

  it('打几个字就能找；找不到、没有单子、读不出来都说清楚', async () => {
    load.mockResolvedValue([]);
    await open([guide('issue', '教我发料')]);
    expect(page.text()).toContain('现在没有要办的单子。');
    vi.useFakeTimers();
    await page.get('input[aria-label="找单子"]').setValue('HT9');
    await vi.advanceTimersByTimeAsync(400);
    expect(load).toHaveBeenLastCalledWith('HT9');
    expect(page.text()).toContain('没有找到含“HT9”、现在能办的单子');
    load.mockRejectedValueOnce(new Error('断网'));
    await page.get('input[aria-label="找单子"]').trigger('keydown', { key: 'Enter' });
    await vi.advanceTimersByTimeAsync(10);
    expect(page.get('[role="alert"]').text()).toContain('单子没有读出来');
  });
});
