import { nextTick, watch } from 'vue';
import type { SelectInstance } from 'element-plus';
import { usePageActive } from '@/composables/usePageActive';

export interface GuidedField {
  /** 下拉框；字段还没显示时返回空 */
  select: () => SelectInstance | null | undefined;
  filled: () => boolean;
}

/** 手机上弹出的键盘和下拉会挡住整页，只在电脑上引导 */
const wideScreen = () => window.innerWidth >= 768;

const pause = (ms: number) =>
  new Promise(resolve => {
    setTimeout(resolve, ms);
  });

/** 共用弹窗先显示在左上角，算好位置（写入 left）后才移到中间并接管焦点；提前展开，下拉会留在原处或被关掉 */
async function dialogPlaced(element: Element | undefined) {
  const dialog = element?.closest?.<HTMLElement>('.app-window-dialog:not(.is-embedded)');
  if (!dialog) return;
  const waitForPlace = async (rounds: number): Promise<void> => {
    if (dialog.style.left || !rounds) return;
    await pause(30);
    await waitForPlace(rounds - 1);
  };
  await waitForPlace(50);
}

async function expand(select: () => SelectInstance | null | undefined, stillWanted: () => boolean) {
  await dialogPlaced(select()?.$el);
  const target = select();
  if (!target || !stillWanted()) return;
  target.focus();
  if (!target.expanded) target.toggleMenu();
}

/** 空白新建页打开后，直接弹出第一步的选择窗口 */
export function useGuidedDialog() {
  const active = usePageActive();
  return (open: () => void) => {
    if (active.value && wideScreen()) open();
  };
}

/**
 * 空白新建页自动展开第一个下拉，选完一项接着展开下一项。
 * 带着数据进来（第一项已填）时不引导；改前面已选过的内容也不会再弹。
 */
export function useGuidedFields(fields: GuidedField[], ready: () => boolean) {
  const active = usePageActive();
  const nextField = () => {
    const index = fields.findIndex(field => !field.filled());
    return index < 0 ? fields.length : index;
  };
  let started = false;
  let reached = -1;

  watch(
    () => (ready() ? nextField() : -1),
    async index => {
      if (index < 0) return;
      if (!started) {
        started = true;
        // 第一项已经有值，说明是从别的页面带过来的
        if (index > 0) reached = fields.length;
      }
      if (index <= reached) return;
      reached = index;
      await nextTick();
      const wanted = () => active.value && wideScreen() && index === nextField();
      const field = fields[index];
      if (field && wanted()) await expand(field.select, wanted);
    },
    { immediate: true, flush: 'post' }
  );
}
