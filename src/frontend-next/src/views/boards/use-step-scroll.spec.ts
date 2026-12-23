import { defineComponent, h, ref } from 'vue';
import { mount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useStepScroll } from './use-step-scroll';

let reduced = false;
let resize: () => void;
let frame: FrameRequestCallback | undefined;
let clock = 0;

/** 三行、每行 40px 的列表放在 100px 高的窗口里 */
function setup(contentHeight = 120) {
  const viewport = document.createElement('div');
  const content = document.createElement('div');
  const size = { height: contentHeight };
  Object.defineProperty(viewport, 'clientHeight', { value: 100 });
  Object.defineProperty(content, 'offsetHeight', { get: () => size.height });
  [0, 40, 80].forEach(top => {
    const row = document.createElement('p');
    Object.defineProperty(row, 'offsetTop', { value: top });
    content.append(row);
  });
  let state!: ReturnType<typeof useStepScroll>;
  const wrapper = mount(
    defineComponent({
      setup() {
        state = useStepScroll(ref(viewport), ref(content), { interval: 3000 });
        return () => h('div');
      }
    })
  );
  return { viewport, size, state, wrapper };
}

/** 等到下一次滚动开始并把滑动播完 */
function playStep() {
  vi.advanceTimersByTime(3000);
  for (let step = 0; frame && step < 60; step += 1) {
    const run = frame;
    frame = undefined;
    run((clock += 20));
  }
}

beforeEach(() => {
  reduced = false;
  frame = undefined;
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  vi.stubGlobal('requestAnimationFrame', (next: FrameRequestCallback) => {
    frame = next;
    return 1;
  });
  vi.stubGlobal('cancelAnimationFrame', () => (frame = undefined));
  vi.stubGlobal('matchMedia', () => ({ matches: reduced, addEventListener() {}, removeEventListener() {} }));
  // 用普通函数当构造器，记下回调，由用例决定何时触发
  vi.stubGlobal('ResizeObserver', function observer(next: () => void) {
    resize = next;
    return { observe: vi.fn(), disconnect: vi.fn() };
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('看板表格轮播', () => {
  it('每次正好滚一行，滚完一整份后回到开头', () => {
    const { viewport, state, wrapper } = setup();
    vi.advanceTimersByTime(1500);
    expect(state.looping.value).toBe(true);
    const stops = [1, 2, 3, 4].map(() => {
      playStep();
      return viewport.scrollTop;
    });
    expect(stops).toEqual([40, 80, 0, 40]);
    wrapper.unmount();
    expect(vi.getTimerCount()).toBe(0);
  });

  it('鼠标停留时暂停，离开后继续', () => {
    const { viewport, state, wrapper } = setup();
    vi.advanceTimersByTime(1500);
    playStep();
    const before = viewport.scrollTop;
    state.pauseEvents.mouseenter();
    playStep();
    expect(viewport.scrollTop).toBe(before);
    state.pauseEvents.mouseleave();
    playStep();
    expect(viewport.scrollTop).not.toBe(before);
    wrapper.unmount();
  });

  it('键盘聚焦时暂停；鼠标点一下不会让大屏一直停着', () => {
    const { viewport, state, wrapper } = setup();
    const focus = (visible: boolean) =>
      state.pauseEvents.focusin({ target: { matches: () => visible } } as unknown as FocusEvent);
    vi.advanceTimersByTime(1500);
    playStep();
    const before = viewport.scrollTop;
    focus(true);
    playStep();
    expect(viewport.scrollTop).toBe(before);
    focus(false);
    playStep();
    expect(viewport.scrollTop).not.toBe(before);
    wrapper.unmount();
  });

  it('内容放得下，或系统要求减少动态效果时不滚动', () => {
    const { size, state, wrapper } = setup();
    size.height = 80;
    resize();
    expect(state.looping.value).toBe(false);
    wrapper.unmount();
    reduced = true;
    const still = setup();
    expect(still.state.looping.value).toBe(false);
    still.wrapper.unmount();
  });
});
