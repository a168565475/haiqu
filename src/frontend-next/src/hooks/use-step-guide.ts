import { computed, nextTick, onScopeDispose, ref, shallowRef, watch } from 'vue';

export interface GuideStep {
  key: string;
  /** 属于第几大步，从 0 开始 */
  phase: number;
  /** 一句话说清现在做什么 */
  text: string;
  tip?: string;
  /** 提交前给用户核对的内容 */
  list?: string[];
  /** 亮起来的位置；没有时气泡放在屏幕下方 */
  target?: () => Element | null | undefined;
  /** 亮的是整张表时，要填的是哪一格；表太宽就先滚到这一格 */
  reveal?: () => Element | null | undefined;
  done: boolean;
  /** 正在打字或多选时停在原处，离开后才去下一步；打字的可以按回车离开 */
  hold?: 'typing' | 'choosing';
  /** 走到这一步时把光标放进去 */
  autoFocus?: boolean;
  action?: { label: string; run: () => void };
}

const inputOf = (element: Element | null | undefined) =>
  element?.matches('input') ? (element as HTMLInputElement) : element?.querySelector<HTMLInputElement>('input');

/**
 * 按页面当前的填写情况算出该做哪一步：第一个没完成的。
 * 步骤由表单状态推出，不轮询、不监听整页变化；停用后不留任何监听。
 */
export function useStepGuide(steps: () => GuideStep[], running: () => boolean) {
  const focused = shallowRef<Element | null>(null);
  const heldKey = ref('');

  const current = computed(() => {
    if (!running()) return undefined;
    const all = steps();
    return all.find(step => step.key === heldKey.value) ?? all.find(step => !step.done);
  });

  function release() {
    heldKey.value = '';
  }

  /** 记下光标在哪一步里；在那里停着，离开后才往下走 */
  function track(element: Element) {
    focused.value = element;
    heldKey.value = steps().find(step => step.hold && step.target?.()?.contains(element))?.key ?? '';
  }

  function focusStep(step: GuideStep | undefined) {
    const input = inputOf(step?.target?.());
    if (!input) return;
    // 页面自己已经把光标放好了，不会再有获得光标的事件
    if (input === document.activeElement) {
      track(input);
      return;
    }
    // 滚到眼前由亮框负责，浏览器自带的滚动只露出光标，还会打断它
    input.focus({ preventScroll: true });
    if (step?.hold === 'typing') input.select();
  }

  function handleFocus(event: FocusEvent) {
    track(event.target as Element);
  }

  function handleBlur(event: FocusEvent) {
    // 切到别的窗口时输入框仍是当前元素，回来后接着填
    if (event.relatedTarget || document.activeElement !== event.target) release();
  }

  async function handleKeydown(event: KeyboardEvent) {
    if (event.key !== 'Enter' || event.isComposing || event.keyCode === 229) return;
    const held = current.value;
    if (held?.hold !== 'typing' || held.key !== heldKey.value) return;
    const input = event.target as HTMLInputElement;
    // 空着按回车，照表格自己的规矩跳到下一行
    if (!held.done && !input.value?.trim()) return;
    // 表格自己也用回车往下跳，这里先处理，按引导的顺序走
    event.preventDefault();
    event.stopPropagation();
    // 填得不对就留在原处改
    if (!held.done) {
      input.select?.();
      return;
    }
    release();
    input.blur();
    await nextTick();
    // 只把光标送到下一处要填的地方，不送到提交按钮，免得多按一次回车就提交了
    if (current.value?.hold) focusStep(current.value);
  }

  function listen(on: boolean) {
    const method = on ? 'addEventListener' : 'removeEventListener';
    document[method]('focusin', handleFocus as EventListener);
    document[method]('focusout', handleBlur as EventListener);
    document[method]('keydown', handleKeydown as unknown as EventListener, true);
  }

  watch(
    running,
    on => {
      listen(on);
      if (!on) release();
      else if (document.activeElement instanceof HTMLInputElement) track(document.activeElement);
    },
    { immediate: true }
  );
  onScopeDispose(() => listen(false));

  watch(
    () => current.value?.key,
    async () => {
      await nextTick();
      const step = current.value;
      const active = document.activeElement;
      // 用户正在别处打字时不抢光标
      const typingElsewhere = active instanceof HTMLInputElement && !active.closest('.el-select');
      if (step?.autoFocus && !typingElsewhere) focusStep(step);
    },
    { flush: 'post' }
  );

  return { current, focused };
}
