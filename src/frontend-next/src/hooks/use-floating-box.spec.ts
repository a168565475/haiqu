import { mount } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';
import { EDGE, fitBox, resizeBox, useFloatingBox } from './use-floating-box';
import type { FloatingBox } from './use-floating-box';

const view = { width: 1000, height: 800 };
const min = { width: 300, height: 300 };
const limits = { min, view };
const start = { right: 24, bottom: 72, width: 400, height: 600 };

describe('浮动窗的位置和大小', () => {
  it('不出屏幕，也不小于最小；屏幕比最小还小时跟着屏幕走', () => {
    expect(fitBox({ ...start, right: -50, bottom: 900 }, limits)).toEqual({ ...start, right: EDGE, bottom: 192 });
    expect(fitBox({ ...start, width: 5000, height: 10 }, limits)).toEqual({
      right: EDGE,
      bottom: 72,
      width: 984,
      height: 300
    });
    expect(fitBox(start, { min, view: { width: 280, height: 200 } })).toEqual({
      right: 8,
      bottom: 8,
      width: 264,
      height: 184
    });
  });

  it('拖哪条边，对面那条边不动', () => {
    expect(resizeBox(start, { edge: 'nw', x: -100, y: -50 }, limits)).toEqual({ ...start, width: 500, height: 650 });
    expect(resizeBox(start, { edge: 'se', x: -60, y: -40 }, limits)).toEqual({
      right: 84,
      bottom: 112,
      width: 340,
      height: 560
    });
    // 缩到最小以后再往里拖，窗口不能跟着跑
    expect(resizeBox(start, { edge: 'e', x: -900, y: 0 }, limits)).toEqual({ ...start, right: 124, width: 300 });
    expect(resizeBox(start, { edge: 'w', x: -9000, y: 0 }, limits)).toEqual({ ...start, width: 968 });
  });

  function use(saved: FloatingBox | null = null) {
    const save = vi.fn();
    let box!: ReturnType<typeof useFloatingBox>;
    const wrapper = mount({
      setup() {
        box = useFloatingBox({ saved, initial: start, min, save });
        return () => null;
      }
    });
    return { box, save, wrapper };
  }
  const pointer = (type: string, x: number, y: number) =>
    new MouseEvent(type, { clientX: x, clientY: y, button: 0 }) as PointerEvent;

  it('拖动后松手才记住；动不到几个像素算点击', () => {
    window.innerWidth = 1000;
    window.innerHeight = 800;
    const { box, save } = use();
    box.drag(pointer('pointerdown', 500, 500));
    window.dispatchEvent(pointer('pointermove', 502, 501));
    window.dispatchEvent(pointer('pointerup', 502, 501));
    expect(save).not.toHaveBeenCalled();
    expect(box.wasDragged()).toBe(false);

    box.drag(pointer('pointerdown', 500, 500));
    window.dispatchEvent(pointer('pointermove', 400, 480));
    expect(box.box.value).toEqual({ ...start, right: 124, bottom: 92 });
    expect(save).not.toHaveBeenCalled();
    window.dispatchEvent(pointer('pointerup', 400, 480));
    expect(save).toHaveBeenCalledExactlyOnceWith({ ...start, right: 124, bottom: 92 });
    expect([box.wasDragged(), box.wasDragged()]).toEqual([true, false]);
    window.dispatchEvent(pointer('pointermove', 0, 0));
    expect(box.box.value.right).toBe(124);
  });

  it.each([
    [{ right: 24, bottom: 72, width: 400 }],
    [{ ...start, height: '600' }],
    [{ ...start, right: Number.NaN }],
    ['x']
  ])('存坏了就用默认的位置：%j', saved => {
    expect(use(saved as unknown as FloatingBox).box.box.value).toEqual(start);
  });

  it('用上次的位置打开；卸载后不再跟着鼠标', () => {
    const { box, wrapper } = use({ ...start, right: 200 });
    expect(box.style.value.right).toBe('200px');
    box.drag(pointer('pointerdown', 500, 500));
    wrapper.unmount();
    window.dispatchEvent(pointer('pointermove', 100, 100));
    expect(box.box.value.right).toBe(200);
  });
});
