import { computed, onBeforeUnmount, ref } from 'vue';
import { useWindowSize } from '@vueuse/core';

/** 离右边、下边多远。这样记，浏览器窗口变大变小时还贴着原来那个角 */
export interface FloatingBox {
  right: number;
  bottom: number;
  width: number;
  height: number;
}

/** 从哪条边或哪个角改大小 */
export type ResizeEdge = 'n' | 'e' | 's' | 'w' | 'ne' | 'nw' | 'se' | 'sw';

interface Size {
  width: number;
  height: number;
}

interface Limits {
  min: Size;
  /** 浏览器窗口 */
  view: Size;
}

interface FloatingOptions {
  /** 上次的位置和大小；没有就用 initial */
  saved?: FloatingBox | null;
  initial: FloatingBox;
  min: Size;
  save: (box: FloatingBox) => void;
}

/** 离屏幕边至少留这么多 */
export const EDGE = 8;
/** 移动不到这么多算点击，不算拖 */
const CLICK_SLOP = 4;

/** 存坏了（缺一项、不是数字）就当没存过，不然窗口不知道跑哪去，也拖不回来 */
const isBox = (value?: FloatingBox | null): value is FloatingBox =>
  Boolean(value) && [value!.right, value!.bottom, value!.width, value!.height].every(Number.isFinite);

const between = (value: number, low: number, high: number) => Math.min(Math.max(value, low), Math.max(low, high));

/** 不出屏幕：先收大小，再收位置 */
export function fitBox(box: FloatingBox, { min, view }: Limits): FloatingBox {
  const width = between(box.width, Math.min(min.width, view.width - EDGE * 2), view.width - EDGE * 2);
  const height = between(box.height, Math.min(min.height, view.height - EDGE * 2), view.height - EDGE * 2);
  return {
    width,
    height,
    right: between(box.right, EDGE, view.width - width - EDGE),
    bottom: between(box.bottom, EDGE, view.height - height - EDGE)
  };
}

/** 拖哪条边，对面那条边不动 */
export function resizeBox(
  start: FloatingBox,
  { edge, x, y }: { edge: ResizeEdge; x: number; y: number },
  limits: Limits
): FloatingBox {
  const { min, view } = limits;
  const box = { ...start };
  if (edge.includes('w')) box.width = between(start.width - x, min.width, view.width - EDGE - start.right);
  if (edge.includes('e')) {
    box.width = between(start.width + x, min.width, start.width + start.right - EDGE);
    box.right = start.right - (box.width - start.width);
  }
  if (edge.includes('n')) box.height = between(start.height - y, min.height, view.height - EDGE - start.bottom);
  if (edge.includes('s')) {
    box.height = between(start.height + y, min.height, start.height + start.bottom - EDGE);
    box.bottom = start.bottom - (box.height - start.height);
  }
  return fitBox(box, limits);
}

/** 浮在页面上、能拖能改大小的一块；松手时记住 */
export function useFloatingBox({ saved, initial, min, save }: FloatingOptions) {
  const { width, height } = useWindowSize();
  const limits = computed(() => ({ min, view: { width: width.value, height: height.value } }));
  const wanted = ref<FloatingBox>(isBox(saved) ? saved : initial);
  /** 屏幕变小只是暂时收着，换回大屏幕还是原来的大小 */
  const box = computed(() => fitBox(wanted.value, limits.value));
  const style = computed(() => ({
    right: `${box.value.right}px`,
    bottom: `${box.value.bottom}px`,
    width: `${box.value.width}px`,
    height: `${box.value.height}px`
  }));

  let stop = () => {};
  let dragged = false;

  function track(event: PointerEvent, change: (start: FloatingBox, delta: { x: number; y: number }) => FloatingBox) {
    if (event.button !== 0) return;
    stop();
    dragged = false;
    const start = box.value;
    const { clientX, clientY, pointerId, target } = event;

    const move = (moved: PointerEvent) => {
      const delta = { x: moved.clientX - clientX, y: moved.clientY - clientY };
      if (!dragged && Math.hypot(delta.x, delta.y) < CLICK_SLOP) return;
      dragged = true;
      wanted.value = change(start, delta);
    };
    const end = () => {
      stop();
      if (dragged) save(wanted.value);
    };
    // 拖过内嵌的文件预览时，也要继续收到移动
    if (target instanceof Element) target.setPointerCapture?.(pointerId);
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', end);
    stop = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', end);
      window.removeEventListener('pointercancel', end);
      stop = () => {};
    };
  }

  function drag(event: PointerEvent) {
    track(event, (start, { x, y }) =>
      fitBox({ ...start, right: start.right - x, bottom: start.bottom - y }, limits.value)
    );
  }
  function resize(event: PointerEvent, edge: ResizeEdge) {
    event.preventDefault();
    track(event, (start, delta) => resizeBox(start, { edge, ...delta }, limits.value));
  }
  /** 刚才是拖不是点；问一次就清掉 */
  function wasDragged() {
    const value = dragged;
    dragged = false;
    return value;
  }

  onBeforeUnmount(() => stop());

  return { box, style, drag, resize, wasDragged };
}
