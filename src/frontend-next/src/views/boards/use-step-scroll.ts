import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import type { Ref } from 'vue';

const glideDuration = 700;
let mounted = 0;

/**
 * 看板表格的轮播：停几秒，滚一行，停留时文字静止可读。
 * 内容超出时由组件多渲染一份副本，滚过一整份后无感回到开头。
 * 鼠标停留、键盘聚焦、页面在后台、系统要求减少动态效果时不动。
 */
export function useStepScroll(
  viewport: Ref<HTMLElement | undefined>,
  content: Ref<HTMLElement | undefined>,
  options: { interval: number; headerHeight?: number }
) {
  const hovered = ref(false);
  const focused = ref(false);
  const paused = computed(() => hovered.value || focused.value);
  const looping = ref(false);
  let timer: ReturnType<typeof setTimeout> | undefined;
  let frame = 0;
  let observer: ResizeObserver | undefined;
  let media: MediaQueryList | undefined;

  function measure() {
    const height = content.value?.offsetHeight ?? 0;
    const available = (viewport.value?.clientHeight ?? 0) - (options.headerHeight ?? 0);
    looping.value = !media?.matches && available > 0 && height > available + 1;
  }

  /** 下一行的位置；已经在最后一行时，是副本的开头 */
  function nextStop(position: number, height: number) {
    const rows = Array.from(content.value?.children ?? []) as HTMLElement[];
    const start = rows[0]?.offsetTop ?? 0;
    return rows.map(row => row.offsetTop - start).find(top => top > position + 1) ?? height;
  }

  function glide(element: HTMLElement, distance: { from: number; to: number; height: number }) {
    const { from, to, height } = distance;
    let begun: number | undefined;
    const move = (time: number) => {
      begun ??= time;
      const progress = Math.min((time - begun) / glideDuration, 1);
      element.scrollTop = from + (to - from) * (1 - (1 - progress) ** 3);
      if (progress < 1 && !paused.value) frame = requestAnimationFrame(move);
      else if (element.scrollTop >= height - 1) element.scrollTop -= height;
    };
    frame = requestAnimationFrame(move);
  }

  function step() {
    timer = setTimeout(step, options.interval);
    const element = viewport.value;
    const height = content.value?.offsetHeight ?? 0;
    if (!element || !height || !looping.value || paused.value || document.hidden) return;
    const from = element.scrollTop % height;
    glide(element, { from, to: nextStop(from, height), height });
  }

  function reset() {
    cancelAnimationFrame(frame);
    if (viewport.value) viewport.value.scrollTop = 0;
    measure();
  }

  onMounted(() => {
    media = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    media?.addEventListener('change', reset);
    if (typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(measure);
      [viewport.value, content.value].forEach(element => element && observer?.observe(element));
    }
    measure();
    // 同屏几块错开半秒起步，不会一起跳
    timer = setTimeout(step, options.interval + (mounted % 4) * 500);
    mounted += 1;
  });
  onBeforeUnmount(() => {
    clearTimeout(timer);
    cancelAnimationFrame(frame);
    observer?.disconnect();
    media?.removeEventListener('change', reset);
  });

  /** 绑在滚动区上：停留或聚焦时暂停 */
  const pauseEvents = {
    mouseenter: () => (hovered.value = true),
    mouseleave: () => (hovered.value = false),
    // 鼠标点一下不算，键盘操作才停，否则大屏被点过之后就不再轮播
    focusin: (event: FocusEvent) => (focused.value = (event.target as HTMLElement).matches(':focus-visible')),
    focusout: () => (focused.value = false)
  };
  return { looping, pauseEvents, reset };
}
