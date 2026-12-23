import { defineComponent, reactive, ref } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { pageActiveKey } from '@/composables/usePageActive';
import { useGuidedFields } from './use-guided-start';

const fakeSelect = () => ({ focus: vi.fn(), expanded: false, toggleMenu: vi.fn() });

function mountGuide(initial = { task: '', workshop: '' }, active = true) {
  const form = reactive(initial);
  const ready = ref(false);
  const selects = [fakeSelect(), fakeSelect()];
  mount(
    defineComponent({
      setup() {
        useGuidedFields(
          [
            { select: () => selects[0] as never, filled: () => Boolean(form.task) },
            { select: () => selects[1] as never, filled: () => Boolean(form.workshop) }
          ],
          () => ready.value
        );
        return () => null;
      }
    }),
    { global: { provide: { [pageActiveKey as symbol]: ref(active) } } }
  );
  return { form, ready, opened: () => selects.map(item => item.toggleMenu.mock.calls.length) };
}

describe('空白新建页的第一步引导', () => {
  const width = window.innerWidth;
  afterEach(() => (window.innerWidth = width));

  it('读完资料展开第一项，选完接着展开下一项，改选时不再弹', async () => {
    const page = mountGuide();
    await flushPromises();
    expect(page.opened()).toEqual([0, 0]);
    page.ready.value = true;
    await flushPromises();
    expect(page.opened()).toEqual([1, 0]);
    page.form.task = 't1';
    await flushPromises();
    expect(page.opened()).toEqual([1, 1]);
    page.form.workshop = 'w1';
    await flushPromises();
    page.form.task = '';
    page.form.workshop = '';
    await flushPromises();
    expect(page.opened()).toEqual([1, 1]);
  });

  it('带着数据进来、页面在后台或手机上都不弹', async () => {
    const preset = mountGuide({ task: 't1', workshop: '' });
    const background = mountGuide(undefined, false);
    window.innerWidth = 390;
    const phone = mountGuide();
    [preset, background, phone].forEach(page => (page.ready.value = true));
    await flushPromises();
    expect([preset, background, phone].map(page => page.opened())).toEqual([
      [0, 0],
      [0, 0],
      [0, 0]
    ]);
  });

  it('在弹窗里等弹窗排好位置再展开，等待期间已选好就不再弹', async () => {
    vi.useFakeTimers();
    try {
      const dialog = document.createElement('div');
      dialog.className = 'app-window-dialog';
      const field = dialog.appendChild(document.createElement('div'));
      const mountInDialog = () => {
        const chosen = ref(false);
        const select = { ...fakeSelect(), $el: field };
        mount(
          defineComponent({
            setup() {
              useGuidedFields([{ select: () => select as never, filled: () => chosen.value }], () => true);
              return () => null;
            }
          }),
          { global: { provide: { [pageActiveKey as symbol]: ref(true) } } }
        );
        return { chosen, select };
      };
      const first = mountInDialog();
      const second = mountInDialog();
      await vi.advanceTimersByTimeAsync(300);
      expect(first.select.toggleMenu).not.toHaveBeenCalled();
      second.chosen.value = true;
      dialog.style.left = '160px';
      await vi.advanceTimersByTimeAsync(60);
      expect(first.select.toggleMenu).toHaveBeenCalledTimes(1);
      expect(second.select.toggleMenu).not.toHaveBeenCalled();
    } finally {
      vi.useRealTimers();
    }
  });
});
