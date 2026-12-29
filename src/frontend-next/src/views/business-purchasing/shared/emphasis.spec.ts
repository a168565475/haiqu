import { nextTick } from 'vue';
import { mount } from '@vue/test-utils';
import { afterEach, describe, expect, it } from 'vitest';
import { hasEmphasis, plainText, readRuns, splitAt, toggleEmphasis, writeRuns } from './emphasis';
import RichText from './rich-text.vue';

afterEach(() => {
  document.body.innerHTML = '';
});

describe('红字和加大', () => {
  it('拆开再合上不变，写坏的记号当普通字', () => {
    const text = '头[[红大:{交期}]]中[[红:甲]][[大:乙]]尾[[紫:丙]]';
    expect(plainText(text)).toBe('头{交期}中甲乙尾[[紫:丙]]');
    expect(writeRuns(readRuns('头[[红大:{交期}]]中[[红:甲]]'))).toBe('头[[红大:{交期}]]中[[红:甲]]');
    expect(writeRuns([{ text: 'a]]b', red: true, big: false }])).toBe('[[红:a]b]]');
  });

  it('选中几个字标红，再点一次取消；跨着标过的字也对', () => {
    const red = toggleEmphasis('五层纸箱封牢', [0, 4], 'red');
    expect(red).toBe('[[红:五层纸箱]]封牢');
    const both = toggleEmphasis(red, [2, 6], 'big');
    expect(both).toBe('[[红:五层]][[红大:纸箱]][[大:封牢]]');
    expect(hasEmphasis(both, [0, 4], 'red')).toBe(true);
    expect(toggleEmphasis(red, [0, 4], 'red')).toBe('五层纸箱封牢');
  });

  it('找到条款里的空，带着外面的记号', () => {
    expect(splitAt('前[[红大:{包装}]]后', '{包装}')).toEqual({
      found: true,
      before: '前',
      token: '[[红大:{包装}]]',
      after: '后',
      red: true,
      big: true
    });
    expect(splitAt('{包装}后', '{包装}')).toMatchObject({ token: '{包装}', after: '后', red: false });
    expect(splitAt('没有空', '')).toMatchObject({ found: false, after: '没有空' });
  });

  it('选中字以后点“红字”，存下记号', async () => {
    const wrapper = mount(RichText, {
      attachTo: document.body,
      props: {
        label: '内容',
        modelValue: '五层纸箱封牢',
        'onUpdate:modelValue': value => wrapper.setProps({ modelValue: value })
      }
    });
    const range = document.createRange();
    const node = wrapper.find('[role="textbox"]').element.firstChild!.firstChild!;
    range.setStart(node, 0);
    range.setEnd(node, 4);
    document.getSelection()!.removeAllRanges();
    document.getSelection()!.addRange(range);
    document.dispatchEvent(new Event('selectionchange'));
    await nextTick();
    document.querySelector<HTMLButtonElement>('.rich-text-tools .is-red')!.click();
    await nextTick();
    await nextTick();
    expect(wrapper.props('modelValue')).toBe('[[红:五层纸箱]]封牢');
    expect(wrapper.find('.rich-text-box .is-red').text()).toBe('五层纸箱');
    wrapper.unmount();
  });
});
