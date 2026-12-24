import { defineComponent, h, nextTick, reactive, ref } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useStepGuide } from './use-step-guide';
import type { GuideStep } from './use-step-guide';

const wrappers: ReturnType<typeof mount>[] = [];
afterEach(() => wrappers.splice(0).forEach(wrapper => wrapper.unmount()));

function setup() {
  const form = reactive({ first: '', second: '' });
  const running = ref(true);
  let guide!: ReturnType<typeof useStepGuide>;
  const find = (id: string) => () => document.getElementById(id);
  const steps = (): GuideStep[] => [
    { key: 'first', phase: 0, text: '填第一格', target: find('first'), done: Boolean(form.first), hold: 'typing' },
    { key: 'second', phase: 0, text: '填第二格', target: find('second'), done: Boolean(form.second), hold: 'typing' },
    { key: 'submit', phase: 1, text: '提交', target: find('submit'), done: false }
  ];
  const Page = defineComponent({
    setup() {
      guide = useStepGuide(steps, () => running.value);
      const field = (id: 'first' | 'second') =>
        h('input', {
          id,
          value: form[id],
          onInput: (event: Event) => (form[id] = (event.target as HTMLInputElement).value)
        });
      return () => h('div', [field('first'), field('second'), h('button', { id: 'submit' })]);
    }
  });
  const wrapper = mount(Page, { attachTo: document.body });
  wrappers.push(wrapper);
  const enter = async (id: string) => {
    await wrapper.get(`#${id}`).trigger('keydown', { key: 'Enter' });
    await flushPromises();
  };
  return { form, running, guide, wrapper, enter };
}

describe('一步步引导', () => {
  it('停在第一个没完成的步骤，已填好的直接跳过', async () => {
    const { form, guide } = setup();
    expect(guide.current.value?.key).toBe('first');
    form.first = '1';
    await nextTick();
    expect(guide.current.value?.key).toBe('second');
  });

  it('打字时不跳走，按回车才去下一格，并把光标放过去', async () => {
    const { guide, wrapper, enter } = setup();
    const first = wrapper.get<HTMLInputElement>('#first');
    first.element.focus();
    await first.setValue('0');
    expect(guide.current.value?.key).toBe('first');
    await first.setValue('0.5');
    await enter('first');
    expect(guide.current.value?.key).toBe('second');
    expect(document.activeElement?.id).toBe('second');
  });

  it('没填内容按回车不走，填完最后一格按回车也不会落到提交按钮上', async () => {
    const { guide, wrapper, enter, form } = setup();
    form.first = '1';
    await nextTick();
    const second = wrapper.get<HTMLInputElement>('#second');
    second.element.focus();
    await enter('second');
    expect(guide.current.value?.key).toBe('second');
    await second.setValue('2');
    await enter('second');
    expect(guide.current.value?.key).toBe('submit');
    expect(document.activeElement?.id).not.toBe('submit');
  });

  it('离开输入框就继续；回头改填好的一格时跟回去', async () => {
    const { guide, wrapper } = setup();
    const first = wrapper.get<HTMLInputElement>('#first');
    first.element.focus();
    await first.setValue('1');
    first.element.blur();
    expect(guide.current.value?.key).toBe('second');
    first.element.focus();
    await first.setValue('');
    await first.setValue('2');
    expect(guide.current.value?.key).toBe('first');
  });

  it('关掉或离开页面后不再监听', async () => {
    const remove = vi.spyOn(document, 'removeEventListener');
    const { guide, running, wrapper } = setup();
    running.value = false;
    await nextTick();
    expect(guide.current.value).toBeUndefined();
    expect(remove.mock.calls.map(([name]) => name)).toEqual(expect.arrayContaining(['focusin', 'focusout', 'keydown']));
    wrapper.get<HTMLInputElement>('#first').element.focus();
    expect(guide.focused.value).toBeNull();
    remove.mockRestore();
  });
});
