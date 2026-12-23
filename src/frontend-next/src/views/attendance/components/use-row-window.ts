import { onBeforeUnmount, ref, watch } from 'vue';

const BUFFER_ROWS = 4;

/** 每行都有许多输入框的大表：只给看得见的行和正在填的行放输入框，其余行只占位 */
export function useRowWindow(scroller: () => HTMLElement | null | undefined, rowHeight: number) {
  const firstRow = ref(0);
  const screenRows = ref(0);
  const focusedId = ref('');
  let observer: ResizeObserver | undefined;

  function measure() {
    const element = scroller();
    if (element) screenRows.value = Math.ceil(element.clientHeight / rowHeight);
  }

  function track() {
    const element = scroller();
    if (element) firstRow.value = Math.floor(element.scrollTop / rowHeight);
  }

  function backToTop() {
    const element = scroller();
    if (element) element.scrollTop = 0;
    firstRow.value = 0;
  }

  function showEditors(index: number, id: string) {
    if (id === focusedId.value) return true;
    return index >= firstRow.value - BUFFER_ROWS && index < firstRow.value + screenRows.value + BUFFER_ROWS;
  }

  function release(element: HTMLElement | null | undefined) {
    observer?.disconnect();
    element?.removeEventListener('scroll', track);
  }

  watch(
    scroller,
    (element, previous) => {
      release(previous);
      if (!element) return;
      measure();
      track();
      element.addEventListener('scroll', track, { passive: true });
      if (typeof ResizeObserver === 'undefined') return;
      observer = new ResizeObserver(measure);
      observer.observe(element);
    },
    { immediate: true, flush: 'post' }
  );
  onBeforeUnmount(() => release(scroller()));

  return { focusedId, showEditors, backToTop };
}
