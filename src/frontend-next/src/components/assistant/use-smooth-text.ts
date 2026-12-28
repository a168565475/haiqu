import { computed, onBeforeUnmount, ref, watch } from 'vue';

/** 隔这么久写几个字 */
const EVERY = 40;
/** 每次写攒着的几分之一：攒得多写得快，快没了就慢下来，等得到下一批，中间不停 */
const SHARE = 25;
/** 答完了，剩下的快点写完 */
const SHARE_AT_END = 8;

const ROW = /^\s*\|/;
const RULE = /^\s*\|?\s*:?-{2,}/;

/** 没配对的加粗先补上；刚写到标记、后面还没有字的，标记先不出 */
function closeBold(text: string) {
  const trimmed = text.replace(/\*+$/, '');
  if ((trimmed.match(/\*\*/g)?.length ?? 0) % 2 === 0) return trimmed;
  return trimmed.endsWith('**') ? trimmed.slice(0, -2) : `${trimmed}**`;
}

/** 这一行上面同一张表里有没有表头下面那条线；有就是正文行 */
function underRule(before: string) {
  const lines = before.split('\n').slice(0, -1);
  for (let index = lines.length - 1; index >= 0 && ROW.test(lines[index]!); index -= 1) {
    if (RULE.test(lines[index]!)) return true;
  }
  return false;
}

/** 写到一半的格式先收拾好，不露出星号和竖线。表格边写边出，表头要和下面那条线凑齐了才出 */
export function tidy(text: string) {
  const start = text.lastIndexOf('\n') + 1;
  const before = text.slice(0, start);
  const line = text.slice(start);
  if (!ROW.test(line)) return before + closeBold(line);
  if (underRule(before)) {
    const cell = line.lastIndexOf('|') + 1;
    return line.trim() === '|' ? before : before + line.slice(0, cell) + closeBold(line.slice(cell));
  }
  return RULE.test(line) ? before.slice(0, before.lastIndexOf('\n', start - 2) + 1) : before;
}

/** 写到表头了：一次写到线的后面，不然看着像停住 */
export function pastHead(whole: string, at: number) {
  const start = whole.lastIndexOf('\n', at - 1) + 1;
  const [line = '', next, more] = whole.slice(start).split('\n', 3);
  if (!ROW.test(line) || underRule(whole.slice(0, start))) return at;
  if (RULE.test(line)) return next === undefined ? whole.length : start + line.length + 1;
  return more === undefined ? whole.length : start + line.length + next!.length + 2;
}

/** 回答是一批一批取回来的，一次几十个字。匀着写出来，不一顿一顿地跳 */
export function useSmoothText(source: () => string, active: () => boolean) {
  // 打开的时候已经答完的，直接全部显示
  const written = ref(active() ? 0 : source().length);
  const typing = computed(() => written.value < source().length);
  const text = computed(() => {
    const whole = source();
    return typing.value || active() ? tidy(whole.slice(0, written.value)) : whole;
  });
  let timer: ReturnType<typeof setInterval> | undefined;

  function stop() {
    clearInterval(timer);
    timer = undefined;
  }

  function write() {
    const whole = source();
    const left = whole.length - written.value;
    // 页面在后台时计时器会变慢，回来不用慢慢追
    if (document.visibilityState !== 'visible') written.value = whole.length;
    else {
      const next = written.value + Math.max(1, Math.ceil(left / (active() ? SHARE : SHARE_AT_END)));
      written.value = Math.min(whole.length, pastHead(whole, Math.min(next, whole.length)));
    }
    if (!typing.value) stop();
  }

  watch(
    source,
    whole => {
      // 重新答、换了一段：从头写
      if (written.value > whole.length) written.value = 0;
      if (typing.value) timer ??= setInterval(write, EVERY);
    },
    { immediate: true }
  );
  onBeforeUnmount(stop);

  return { text, typing };
}
