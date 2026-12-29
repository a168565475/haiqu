import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessage } from 'element-plus';
import { useAssistantStore } from '@/store/modules/assistant';
import { useAssistantMessagesStore } from '@/store/modules/assistant-messages';
import { useAssistantTodosStore } from '@/store/modules/assistant-todos';
import { apiErrorMessage } from '@/utils/api-error';
import { localStg } from '@/utils/storage';
import type { AssistantHint } from '@/types/assistant';
import { headline } from './message-lines';
import { usePageOpener } from './use-page-opener';

/** 跳多久，跳完才说话 */
export const HOP = 1_000;
/** 一句话留多久；鼠标放上去就不走 */
export const TALK = 9_000;
/** 停在一页不动这么久，才搭一句话 */
export const IDLE = 12_000;

export interface Line {
  kind: 'todo' | 'message' | 'answer' | 'hint';
  text: string;
  run: () => unknown;
  /** 搭的话可以关掉，以后这一页不再说 */
  off?: () => void;
}

/** 正在填、开着弹窗、正带着做，都不插嘴 */
function isBusy() {
  const at = document.activeElement;
  const typing = at instanceof HTMLElement && (at.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(at.tagName));
  const covered = [...document.querySelectorAll<HTMLElement>('.el-overlay, .guide-bubble')].some(
    item => getComputedStyle(item).display !== 'none'
  );
  return typing || covered || document.visibilityState !== 'visible';
}

/** 小助手收着的时候：进来先说有多少事等着办；有新的先跳，停下来再说一句；停在能带着办的页面，搭一句话 */
export function useMascotTalk() {
  const assistant = useAssistantStore();
  const messages = useAssistantMessagesStore();
  const todos = useAssistantTodosStore();
  const route = useRoute();
  const openPage = usePageOpener();
  const hopping = ref(false);
  const line = ref<Line | null>(null);
  let timer: ReturnType<typeof setTimeout> | undefined;
  let idle: ReturnType<typeof setTimeout> | undefined;

  function quiet() {
    clearTimeout(timer);
    hopping.value = false;
    line.value = null;
  }

  function hush(after = TALK) {
    clearTimeout(timer);
    timer = setTimeout(quiet, after);
  }

  function speak(next: Line) {
    line.value = next;
    hush();
  }

  /** 分两步：先跳，停下来再说 */
  function hopThenSpeak(next: () => Line | null) {
    quiet();
    hopping.value = true;
    timer = setTimeout(() => {
      hopping.value = false;
      const said = next();
      if (said) speak(said);
    }, HOP);
  }

  function news(): Line | null {
    const said = headline(messages.fresh);
    if (!said) return null;
    const { text, message } = said;
    return {
      kind: 'message',
      text,
      run: async () => {
        if (!message) return messages.show();
        try {
          return await messages.open(message.id);
        } catch (error) {
          return ElMessage.error(apiErrorMessage(error, { fallback: '这条消息打不开，请再试一次。' }));
        }
      }
    };
  }

  /** 有多少事等着办、多少消息没看；都没有就不说 */
  function waiting(): Line | null {
    const parts = [todos.count && `${todos.count} 件事等着办`, todos.unread && `${todos.unread} 条消息没看`].filter(
      Boolean
    );
    if (!parts.length) return null;
    return {
      kind: 'todo',
      text: `有 ${parts.join('，')}`,
      run: () => {
        if (!todos.count && assistant.hasMessages) return messages.show();
        // 正在答的那一段不能丢
        if (!assistant.activeTurn) assistant.newConversation();
        assistant.opened = true;
        return undefined;
      }
    };
  }

  /** 今天头一次说总数。数没取全时先不说，也不算说过，取全了再说 */
  function greet() {
    const said = todos.whole && !todos.told() ? waiting() : null;
    if (!said) return false;
    todos.markTold();
    quiet();
    speak(said);
    return true;
  }

  /** 先说总数，后面才一条一条报新消息 */
  function announce() {
    if (!todos.ready || line.value?.kind === 'todo') return;
    if (!greet() && messages.fresh.length) hopThenSpeak(news);
  }

  const answer = (): Line => ({ kind: 'answer', text: '你问的有回答了', run: () => (assistant.opened = true) });

  // ── 停在某一页时搭话 ──

  function hintsToday() {
    const day = new Date().toDateString();
    const saved = localStg.get('assistantHints');
    return { day, said: saved?.day === day ? saved.said : [], off: saved?.off ?? [] };
  }

  function runHint({ do: doing, ask }: AssistantHint) {
    const [only, ...others] = doing;
    if (only && !others.length) return openPage(only.path, only.guide);
    assistant.newConversation();
    assistant.opened = true;
    // 好几件事都能带着办：打开让他挑
    return ask ? assistant.send(ask, route.path) : undefined;
  }

  async function chat() {
    const { path } = route;
    if (!assistant.usable) return;
    // 正说着别的，或者他正忙：等一等再说
    if (hopping.value || line.value || isBusy()) {
      waitIdle();
      return;
    }
    await assistant.loadShortcuts();
    const hint = assistant.shortcuts?.hints.find(item => item.path.split('?')[0] === path);
    const today = hintsToday();
    if (!hint || route.path !== path || line.value || today.said.includes(path) || today.off.includes(path)) return;
    localStg.set('assistantHints', { ...today, said: [...today.said, path] });
    speak({
      kind: 'hint',
      text: hint.text,
      run: () => runHint(hint),
      off: () => {
        const now = hintsToday();
        localStg.set('assistantHints', { ...now, off: [...now.off, path] });
        quiet();
      }
    });
  }

  function waitIdle() {
    clearTimeout(idle);
    idle = setTimeout(chat, IDLE);
  }

  watch(() => [messages.arrivals, todos.ready], announce);
  watch(() => todos.whole, greet);
  watch(
    () => assistant.unread,
    value => value && hopThenSpeak(answer)
  );
  watch(
    () => route.path,
    () => {
      if (line.value?.kind === 'hint') quiet();
      waitIdle();
    }
  );

  /** 他在动鼠标、在打字，就不算停着 */
  const events = ['pointerdown', 'keydown', 'wheel'] as const;
  onMounted(() => {
    events.forEach(name => window.addEventListener(name, waitIdle, { passive: true }));
    waitIdle();
    // 收起来、刚进页面时就有的
    announce();
  });
  onBeforeUnmount(() => {
    events.forEach(name => window.removeEventListener(name, waitIdle));
    clearTimeout(idle);
    quiet();
  });

  function run() {
    const said = line.value;
    quiet();
    return said?.run();
  }

  /** 鼠标放上来：话别走；还有没看的、没办的，再说一遍 */
  function hold() {
    clearTimeout(timer);
    hopping.value = false;
    if (!line.value) line.value = messages.fresh.length ? news() : waiting();
  }

  return { hopping, line, run, hold, release: () => hush(1_500) };
}
