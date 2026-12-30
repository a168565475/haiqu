import { computed, onScopeDispose, ref, watch } from 'vue';
import { defineStore } from 'pinia';
import { fetchMessages, fetchNewMessages, openMessage, readAllMessages } from '@/api/assistant';
import { useAssistantStore } from '@/store/modules/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import { desktop } from '@/utils/desktop';
import { localStg } from '@/utils/storage';
import { useAuthStore } from '@/stores/auth';
import type { AssistantMessage } from '@/types/assistant';

/** 开着页面时隔这么久看一次有没有新的 */
export const CHECK_EVERY = 60_000;
/** 第一次用：只算最近一天的，不把攒了几个月的都当新的 */
const FIRST_LOOK = 24 * 3600_000;

/** 智能体里的消息。和铃铛是同一份，这里只管看没看过、冒不冒泡 */
export const useAssistantMessagesStore = defineStore('assistant-messages', () => {
  const assistant = useAssistantStore();
  const auth = useAuthStore();
  const items = ref<AssistantMessage[]>([]);
  const count = ref(0);
  const unread = ref(0);
  const page = ref(0);
  const loading = ref(false);
  const errorText = ref('');
  /** 上次看过“消息”以后新来的，新的在前 */
  const fresh = ref<AssistantMessage[]>([]);
  /** 来过几次新的；小助手据此跳 */
  const arrivals = ref(0);

  const driven = typeof desktop()?.onHeartbeat === 'function';
  const owner = computed(() => {
    if (driven && (!auth.identityReady || auth.accountSwitch?.active || auth.waitingForRole)) return '';
    return assistant.hasMessages && auth.user ? String(auth.user.id) : '';
  });
  const hasMore = computed(() => items.value.length < count.value);

  let after = '';
  let generation = 0;
  let checkedAt = 0;
  let timer: ReturnType<typeof setInterval> | undefined;

  const visible = ref(document.visibilityState === 'visible');
  const reading = computed(() => assistant.opened && assistant.view === 'messages' && (!driven || visible.value));

  function remember(moment: string) {
    if (owner.value) localStg.set('assistantSeen', { ...localStg.get('assistantSeen'), [owner.value]: moment });
  }

  /** 看过“消息”这一页了，不再提醒；没点开的仍标着未读 */
  function markSeen() {
    if (fresh.value[0]) remember(fresh.value[0].created_at);
    fresh.value = [];
  }

  async function check(): Promise<AssistantMessage[]> {
    if (!owner.value) return [];
    const current = generation;
    checkedAt = Date.now();
    try {
      const rows = await fetchNewMessages(after);
      if (current !== generation || !rows.length) return [];
      after = rows[0]!.created_at;
      const known = new Set([...fresh.value, ...items.value].map(row => row.id));
      const added = rows.filter(row => !known.has(row.id));
      if (!added.length) return rows;
      fresh.value = [...added, ...fresh.value];
      unread.value += added.length;
      if (page.value) {
        items.value = [...added, ...items.value];
        count.value += added.length;
      }
      if (reading.value) markSeen();
      else arrivals.value += 1;
      return rows;
    } catch (error) {
      if (driven && current === generation) throw error;
      return [];
    }
  }

  function checkIfDue() {
    if (driven) {
      visible.value = document.visibilityState === 'visible';
      return;
    }
    if (document.visibilityState === 'visible' && Date.now() - checkedAt >= CHECK_EVERY) check();
  }

  async function load(next = 1) {
    if (loading.value || !owner.value) return;
    const current = generation;
    loading.value = true;
    errorText.value = '';
    try {
      const result = await fetchMessages(next);
      if (current !== generation) return;
      const known = new Set(next === 1 ? [] : items.value.map(row => row.id));
      items.value = [...(next === 1 ? [] : items.value), ...result.data.filter(row => !known.has(row.id))];
      count.value = result.count;
      unread.value = result.unread;
      page.value = next;
    } catch (error) {
      if (current === generation) errorText.value = apiErrorMessage(error, { fallback: '消息加载失败，请重试。' });
    } finally {
      if (current === generation) loading.value = false;
    }
  }

  const loadMore = () => load(page.value + 1);

  function putRead(id: string, readAt: string | null) {
    const row = items.value.find(item => item.id === id);
    const wasNew = row ? !row.read_at : fresh.value.some(item => item.id === id);
    if (row) row.read_at = readAt;
    if (wasNew) unread.value = Math.max(0, unread.value - 1);
    fresh.value = fresh.value.filter(item => item.id !== id);
  }

  /** 点开一条：定时报的、后台做完的打开那段对话，别的放在新对话最上面 */
  async function open(id: string) {
    const current = generation;
    const opened = await openMessage(id);
    if (current !== generation) return;
    putRead(id, opened.read_at);
    assistant.opened = true;
    if (opened.conversation_id) await assistant.openConversation(opened.conversation_id);
    else assistant.startAbout(opened);
  }

  async function readAll() {
    const current = generation;
    await readAllMessages();
    if (current !== generation) return;
    const now = new Date().toISOString();
    items.value.forEach(row => {
      row.read_at ??= now;
    });
    unread.value = 0;
    markSeen();
  }

  function show() {
    assistant.opened = true;
    assistant.view = 'messages';
  }

  watch(
    reading,
    value => {
      if (!value) return;
      markSeen();
      load();
    },
    { immediate: true }
  );

  function stop() {
    generation += 1;
    clearInterval(timer);
    document.removeEventListener('visibilitychange', checkIfDue);
  }
  onScopeDispose(stop);

  watch(
    owner,
    value => {
      stop();
      items.value = [];
      fresh.value = [];
      arrivals.value = 0;
      errorText.value = '';
      loading.value = false;
      count.value = 0;
      unread.value = 0;
      page.value = 0;
      if (!value) return;
      after = localStg.get('assistantSeen')?.[value] ?? new Date(Date.now() - FIRST_LOOK).toISOString();
      visible.value = document.visibilityState === 'visible';
      document.addEventListener('visibilitychange', checkIfDue);
      if (!driven) {
        timer = setInterval(checkIfDue, CHECK_EVERY / 4);
        check();
      }
      if (reading.value) load();
    },
    { immediate: true, flush: driven ? 'sync' : 'pre' }
  );

  return {
    items,
    count,
    unread,
    loading,
    errorText,
    fresh,
    arrivals,
    hasMore,
    check,
    load,
    loadMore,
    open,
    readAll,
    show
  };
});
