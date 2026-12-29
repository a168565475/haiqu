import { computed, inject, provide } from 'vue';
import type { InjectionKey, Ref } from 'vue';
import type { Missing } from './missing';

const KEY: InjectionKey<Ref<Set<string>>> = Symbol('contract-blanks');

export function provideBlanks(missing: Ref<Missing[]>) {
  provide(
    KEY,
    computed(() => new Set(missing.value.map(row => row.key)))
  );
}

/** 给格子用：没填的标黄，并留下记号，底部点“还差”时能跳过来 */
export function useBlanks() {
  const keys = inject(KEY, undefined);
  return (key: string) => ({ 'data-blank': key, class: { 'is-blank': keys?.value.has(key) } });
}

export function focusBlank(root: HTMLElement | null, key: string) {
  const cell = [...(root?.querySelectorAll<HTMLElement>('[data-blank]') ?? [])].find(
    item => item.dataset.blank === key
  );
  if (!cell) return;
  cell.scrollIntoView?.({ block: 'center', behavior: 'smooth' });
  cell.querySelector<HTMLElement>('input, textarea, [contenteditable], button')?.focus({ preventScroll: true });
}
