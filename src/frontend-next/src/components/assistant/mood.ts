import { onBeforeUnmount, onMounted, ref } from 'vue';

/** 小助手现在的样子 */
export type Mood =
  'idle' | 'thinking' | 'listening' | 'speaking' | 'unread' | 'answered' | 'sleeping' | 'waking' | 'offline';

/** 这么久没人动鼠标键盘就睡着：睡着的图放完就停，不再占处理器 */
export const SLEEP_AFTER = 120_000;
const WAKE_TAKES = 2_500;
const LOOK_EVERY = 10_000;

/** 没人动就睡着，一动就醒 */
export function useSleep() {
  const rest = ref<'idle' | 'sleeping' | 'waking'>('idle');
  let movedAt = Date.now();
  let look: ReturnType<typeof setInterval> | undefined;
  let waking: ReturnType<typeof setTimeout> | undefined;

  function moved() {
    movedAt = Date.now();
    if (rest.value !== 'sleeping') return;
    rest.value = 'waking';
    waking = setTimeout(() => {
      rest.value = 'idle';
    }, WAKE_TAKES);
  }

  const events = ['pointermove', 'pointerdown', 'keydown', 'wheel'] as const;
  onMounted(() => {
    events.forEach(name => window.addEventListener(name, moved, { passive: true }));
    look = setInterval(() => {
      if (rest.value === 'idle' && Date.now() - movedAt >= SLEEP_AFTER) rest.value = 'sleeping';
    }, LOOK_EVERY);
  });
  onBeforeUnmount(() => {
    events.forEach(name => window.removeEventListener(name, moved));
    clearInterval(look);
    clearTimeout(waking);
  });

  return rest;
}
