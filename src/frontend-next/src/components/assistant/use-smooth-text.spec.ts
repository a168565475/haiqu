import { defineComponent, h, nextTick } from 'vue';
import { mount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { tidy, useSmoothText } from './use-smooth-text';

const Shown = defineComponent({
  props: { source: { type: String, required: true }, active: Boolean },
  setup(props) {
    const { text, typing } = useSmoothText(
      () => props.source,
      () => props.active
    );
    return () => h('p', { class: { typing: typing.value } }, text.value);
  }
});

describe('回答匀着写出来', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('每 0.7 秒来一批、一批几十个字，写出来是小步不停的', async () => {
    const wrapper = mount(Shown, { props: { source: '', active: true } });
    const lengths: number[] = [];
    for (let batch = 1; batch <= 8; batch += 1) {
      // eslint-disable-next-line no-await-in-loop
      await wrapper.setProps({ source: '一'.repeat(60 * batch) });
      for (let tick = 0; tick < 18; tick += 1) {
        vi.advanceTimersByTime(40);
        // eslint-disable-next-line no-await-in-loop
        await nextTick();
        lengths.push(wrapper.text().length);
      }
    }
    const steps = lengths.map((length, index) => length - (lengths[index - 1] ?? 0));
    expect(Math.max(...steps)).toBeLessThanOrEqual(5); // 以前是一下子跳 60 个
    expect(Math.min(...steps)).toBeGreaterThanOrEqual(1); // 两批之间也没有停
    expect(60 * 8 - lengths.at(-1)!).toBeLessThan(60); // 落后不到一批
  });

  it('表格边写边出，不会停一两秒再蹦出一整行', async () => {
    const rows = Array.from({ length: 5 }, (_, row) => `| 第 ${row} 样 | **${'还差很多'.repeat(8)}** |`).join('\n');
    const whole = `先说结论。\n\n| 环节 | 还差什么 |\n|---|---|\n${rows}\n\n${'建议'.repeat(30)}`;
    const wrapper = mount(Shown, { props: { source: '', active: true } });
    let shown = '';
    let still = 0;
    let longest = 0;
    let jump = 0;
    for (let batch = 1; batch <= Math.ceil(whole.length / 60); batch += 1) {
      // eslint-disable-next-line no-await-in-loop
      await wrapper.setProps({ source: whole.slice(0, 60 * batch) });
      for (let tick = 0; tick < 18; tick += 1) {
        vi.advanceTimersByTime(40);
        // eslint-disable-next-line no-await-in-loop
        await nextTick();
        const text = wrapper.element.textContent ?? '';
        still = text === shown ? still + 1 : 0;
        longest = Math.max(longest, still);
        jump = Math.max(jump, text.length - shown.length);
        shown = text;
      }
    }
    expect(longest).toBeLessThanOrEqual(3); // 最多停 0.12 秒
    expect(jump).toBeLessThanOrEqual(30); // 只有表头是一下子出来的
  });

  it('答完了剩下的很快写完；以前答完的直接全部显示', async () => {
    const wrapper = mount(Shown, { props: { source: '一'.repeat(100), active: true } });
    await wrapper.setProps({ active: false });
    vi.advanceTimersByTime(1000);
    await nextTick();
    expect(wrapper.text()).toHaveLength(100);
    expect(mount(Shown, { props: { source: '以前的回答', active: false } }).text()).toBe('以前的回答');
  });

  it('写到一半的格式不露出来', () => {
    expect(tidy('还差 **200')).toBe('还差 **200**');
    expect(tidy('还差 **')).toBe('还差 ');
    expect(tidy('还差 *')).toBe('还差 ');
    expect(tidy('还差 **200 支*')).toBe('还差 **200 支**');
    expect(tidy('**还差** 200')).toBe('**还差** 200');
    expect(tidy('共两种\n\n| 规格 | 库')).toBe('共两种\n\n');
    expect(tidy('共两种\n\n| 规格 | 库存 |\n|---|')).toBe('共两种\n\n');
    const head = '| 规格 | 库存 |\n|---|---|\n';
    expect(tidy(head)).toBe(head);
    expect(tidy(`${head}|`)).toBe(head);
    expect(tidy(`${head}| 20×1.0 | **320`)).toBe(`${head}| 20×1.0 | **320**`);
  });
});
