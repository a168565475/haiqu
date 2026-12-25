import { computed, ref, watch } from 'vue';
import { defineStore } from 'pinia';
import { isAxiosError, isCancel } from 'axios';
import {
  askAssistant,
  deleteConversation,
  deleteFile,
  fetchAssistantStatus,
  fetchConversation,
  fetchConversations,
  forget,
  pollTurn,
  reportTurn,
  changeWatch as sendChangeWatch,
  pressProposal as sendPress,
  priceProposal as sendPrices,
  stopSchedule as sendStopSchedule,
  stopTask as sendStopTask,
  stopTurn,
  uploadFile
} from '@/api/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import { localStg } from '@/utils/storage';
import type {
  AssistantConversation,
  AssistantDraft,
  AssistantGuide,
  AssistantPriceInput,
  AssistantProposal,
  AssistantProposalPress,
  AssistantRemembered,
  AssistantStatus,
  AssistantTurn
} from '@/types/assistant';

const FAST_POLL = 700;
const SLOW_POLL = 1500;
/** 等了这么久还没答完，就放慢 */
const SLOW_AFTER = 30_000;
const MAX_FAILURES = 5;
/** 后台任务做得慢，隔久一点看一次 */
const TASK_POLL = 3000;
const TASK_RETRY = 10_000;

/** 选好还没发出去的文件 */
export interface Attachment {
  key: number;
  name: string;
  size: number;
  /** 传完才有 */
  id: string;
  error: string;
}

/** 企业智能体的对话。放在全局，换页面、切页签都不断。 */
export const useAssistantStore = defineStore('assistant', () => {
  const status = ref<AssistantStatus | null>(null);
  const opened = ref(localStg.get('assistantOpened') ?? false);
  /** 聊天窗收着的时候答完了，还没看 */
  const unread = ref(false);
  const view = ref<'chat' | 'history'>('chat');
  const conversations = ref<AssistantConversation[]>([]);
  const conversationId = ref('');
  const title = ref('');
  const turns = ref<AssistantTurn[]>([]);
  const draft = ref('');
  const sending = ref(false);
  const loading = ref(false);
  const errorText = ref('');
  /** 记住的内容和文件变过几次；开着的“我的智能体”页面据此重新取 */
  const memoryChanges = ref(0);
  const attachments = ref<Attachment[]>([]);

  /** 身份变化后，还在路上的旧请求一律作废 */
  let generation = 0;
  let attachmentKey = 0;
  let owner = '';
  let polling: { turnId: string; controller: AbortController } | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let taskTimer: ReturnType<typeof setTimeout> | undefined;
  let openPage: (path: string, guide?: AssistantGuide) => void = () => {};
  const openedActions = new Set<string>();

  const activeTurn = computed(() => turns.value.find(turn => turn.active) ?? null);
  const visible = computed(() => Boolean(status.value?.can_use));
  const uploading = computed(() => attachments.value.some(item => !item.id && !item.error));
  watch(opened, value => {
    localStg.set('assistantOpened', value);
    if (value) unread.value = false;
  });

  const usable = computed(() => Boolean(status.value?.can_use && status.value.enabled));

  function stopPolling() {
    clearTimeout(timer);
    polling?.controller.abort();
    polling = null;
  }

  function putTurn(turn: AssistantTurn) {
    if (turn.conversation_id !== conversationId.value) return;
    const index = turns.value.findIndex(item => item.id === turn.id);
    if (index === -1) turns.value.push(turn);
    else turns.value[index] = turn;
  }

  function runActions(turn: AssistantTurn) {
    turn.actions.forEach((action, index) => {
      const key = `${turn.id}:${index}`;
      if (!action.now || openedActions.has(key)) return;
      openedActions.add(key);
      openPage(action.path, action.guide);
    });
  }

  /** 同时最多一个取进度的请求：上一个回来了才排下一个 */
  function startPolling(turnId: string) {
    stopPolling();
    const current = { turnId, controller: new AbortController() };
    polling = current;
    const startedAt = Date.now();
    let failures = 0;
    const next = () => {
      timer = setTimeout(tick, Date.now() - startedAt > SLOW_AFTER ? SLOW_POLL : FAST_POLL);
    };
    async function tick() {
      try {
        const turn = await pollTurn(turnId, current.controller.signal);
        if (polling !== current) return;
        failures = 0;
        putTurn(turn);
        runActions(turn);
        if (turn.active) next();
        else {
          polling = null;
          unread.value = !opened.value;
          if (turn.memories.length || turn.exports.length) memoryChanges.value += 1;
        }
      } catch (error) {
        if (polling !== current || isCancel(error)) return;
        failures += 1;
        if (failures < MAX_FAILURES) next();
        else {
          polling = null;
          errorText.value = '暂时取不到回答，请重新打开这个对话。';
        }
      }
    }
    next();
  }

  /** 有后台任务在做的那一问；聊天照常，进度另外看 */
  const taskTurnId = computed(
    () => turns.value.find(turn => !turn.active && turn.tasks.some(task => task.active))?.id ?? ''
  );
  watch(taskTurnId, id => followTask(id));

  function followTask(id: string, wait = TASK_POLL) {
    clearTimeout(taskTimer);
    if (!id) return;
    const current = generation;
    taskTimer = setTimeout(async () => {
      let next = TASK_POLL;
      try {
        const turn = await pollTurn(id);
        if (current !== generation || taskTurnId.value !== id) return;
        putTurn(turn);
        if (!turn.tasks.some(task => task.active)) {
          unread.value = !opened.value;
          if (turn.exports.length) memoryChanges.value += 1;
        }
      } catch {
        next = TASK_RETRY;
      }
      if (current === generation && taskTurnId.value === id) followTask(id, next);
    }, wait);
  }

  async function stopTask(turnId: string, id: string) {
    const saved = await sendStopTask(id);
    const turn = turns.value.find(row => row.id === turnId);
    if (turn) turn.tasks = turn.tasks.map(row => (row.id === saved.id ? saved : row));
  }

  /** 对话里和“我的智能体”页都能取消，两边一起更新 */
  async function changeWatch(id: string, what: 'stop' | 'renew') {
    const saved = await sendChangeWatch(id, what);
    turns.value.forEach(turn => {
      turn.watches = turn.watches.map(row => (row.id === saved.id ? saved : row));
    });
    memoryChanges.value += 1;
  }

  async function stopSchedule(id: string) {
    const saved = await sendStopSchedule(id);
    turns.value.forEach(turn => {
      turn.schedules = turn.schedules.map(row => (row.id === saved.id ? saved : row));
    });
    memoryChanges.value += 1;
  }

  function newConversation() {
    stopPolling();
    unread.value = false;
    conversationId.value = '';
    title.value = '';
    turns.value = [];
    errorText.value = '';
    view.value = 'chat';
  }

  /** key 代表当前是谁；空表示已退出。换了人就清空上一个人的内容，同一个人重复调用没有影响 */
  async function syncIdentity(key: string) {
    if (key === owner) return;
    owner = key;
    generation += 1;
    const current = generation;
    newConversation();
    openedActions.clear();
    conversations.value = [];
    draft.value = '';
    attachments.value = [];
    status.value = null;
    if (!key) return;
    try {
      const value = await fetchAssistantStatus();
      if (current === generation) status.value = value;
    } catch {
      // 取不到状态就不显示入口，不影响 ERP
    }
  }

  async function loadConversations() {
    const current = generation;
    loading.value = true;
    errorText.value = '';
    try {
      const rows = await fetchConversations();
      if (current === generation) conversations.value = rows;
    } catch (error) {
      if (current === generation) errorText.value = apiErrorMessage(error, { fallback: '历史对话加载失败。' });
    } finally {
      loading.value = false;
    }
  }

  function showHistory() {
    view.value = 'history';
    return loadConversations();
  }

  async function openConversation(id: string) {
    const current = generation;
    newConversation();
    conversationId.value = id;
    loading.value = true;
    try {
      const detail = await fetchConversation(id);
      if (current !== generation || conversationId.value !== id) return;
      title.value = detail.title;
      turns.value = detail.turns;
      const active = detail.turns.find(turn => turn.active);
      // 以前要求打开的页面不再打开一次
      detail.turns.forEach(turn => turn.actions.forEach((_, index) => openedActions.add(`${turn.id}:${index}`)));
      if (active) startPolling(active.id);
    } catch (error) {
      if (current !== generation) return;
      const gone = isAxiosError(error) && error.response?.status === 404;
      errorText.value = gone
        ? '这段对话已经删除，或者过期清掉了。'
        : apiErrorMessage(error, { fallback: '对话加载失败。' });
    } finally {
      loading.value = false;
    }
  }

  async function removeConversation(id: string) {
    await deleteConversation(id);
    conversations.value = conversations.value.filter(item => item.id !== id);
    if (conversationId.value !== id) return;
    const { value } = view;
    newConversation();
    view.value = value;
  }

  async function attach(file: File, consent: boolean) {
    const current = generation;
    attachmentKey += 1;
    const key = attachmentKey;
    attachments.value.push({ key, name: file.name, size: file.size, id: '', error: '' });
    let result: Partial<Attachment>;
    try {
      result = { id: (await uploadFile(file, consent)).id };
    } catch (error) {
      result = { error: apiErrorMessage(error, { fallback: '没有传上去，请再试一次。' }) };
    }
    if (current !== generation) return;
    const item = attachments.value.find(row => row.key === key);
    if (item) Object.assign(item, result);
    // 还在传的时候就点了不带：传完也要删掉
    else if (result.id) discard(result.id);
  }

  /** 不发了的文件马上从服务器删掉；没删成也没关系，一天后会清理 */
  function discard(id: string) {
    deleteFile(id).catch(() => {});
  }

  function detach(key: number) {
    const item = attachments.value.find(row => row.key === key);
    attachments.value = attachments.value.filter(row => row.key !== key);
    if (item?.id) discard(item.id);
  }

  async function send(question: string, page: string) {
    if (!question.trim() || sending.value || activeTurn.value || uploading.value) return false;
    const current = generation;
    const from = conversationId.value;
    sending.value = true;
    errorText.value = '';
    try {
      const fileIds = attachments.value.map(item => item.id).filter(Boolean);
      const turn = await askAssistant({
        question,
        conversation_id: from || undefined,
        page,
        ...(fileIds.length ? { file_ids: fileIds } : {})
      });
      if (current === generation) attachments.value = [];
      if (fileIds.length) memoryChanges.value += 1;
      if (current !== generation || conversationId.value !== from) return true;
      conversationId.value = turn.conversation_id;
      title.value ||= question.trim().slice(0, 30);
      putTurn(turn);
      startPolling(turn.id);
      return true;
    } catch (error) {
      if (current === generation) errorText.value = apiErrorMessage(error, { fallback: '没有发出去，请再试一次。' });
      return false;
    } finally {
      sending.value = false;
    }
  }

  async function stop() {
    const turn = activeTurn.value;
    if (!turn) return;
    try {
      const stopped = await stopTurn(turn.id);
      // 停的时候可能已经换到别的对话，不能把那边的进度也停了
      if (!stopped.active && polling?.turnId === stopped.id) stopPolling();
      putTurn(stopped);
    } catch (error) {
      errorText.value = apiErrorMessage(error, { fallback: '没有停下来，请再试一次。' });
    }
  }

  async function report(turnId: string, wrong: boolean, note = '') {
    putTurn(await reportTurn(turnId, wrong, note));
  }

  async function undoRemembered(turnId: string, item: AssistantRemembered) {
    await forget(item.kind, item.id);
    const turn = turns.value.find(row => row.id === turnId);
    if (turn) turn.memories = turn.memories.filter(row => row.id !== item.id);
    memoryChanges.value += 1;
  }

  /** 备好的表保存以后，对话里跟着变 */
  function updateDraft(saved: AssistantDraft) {
    for (const turn of turns.value) turn.drafts = turn.drafts.map(row => (row.id === saved.id ? saved : row));
  }

  /** 点了确认卡上的按钮；撤回会多出一张卡，接在后面 */
  async function pressProposal(
    turnId: string,
    id: string,
    { action, items }: { action: AssistantProposalPress; items?: number[] }
  ) {
    return keepProposal(turnId, await sendPress(id, action, items));
  }

  /** 本人在卡片上填了单价 */
  async function priceProposal(turnId: string, id: string, prices: AssistantPriceInput[]) {
    return keepProposal(turnId, await sendPrices(id, prices));
  }

  async function keepProposal(turnId: string, saved: AssistantProposal) {
    const turn = turns.value.find(row => row.id === turnId);
    if (!turn) return saved;
    const known = turn.proposals.some(row => row.id === saved.id);
    turn.proposals = known
      ? turn.proposals.map(row => (row.id === saved.id ? saved : row))
      : [...turn.proposals, saved];
    // 撤回执行以后，原来那张就不能再撤回了
    if (saved.state === 'DONE' && saved.reverses_id) await reloadTurn(turnId);
    return saved;
  }

  async function reloadTurn(turnId: string) {
    try {
      putTurn(await pollTurn(turnId));
    } catch {
      // 取不到就保持现在显示的，下次打开对话会重新取
    }
  }

  function setPageOpener(opener: (path: string) => void) {
    openPage = opener;
  }

  return {
    status,
    opened,
    unread,
    view,
    conversations,
    conversationId,
    title,
    turns,
    draft,
    sending,
    loading,
    errorText,
    memoryChanges,
    attachments,
    uploading,
    activeTurn,
    visible,
    usable,
    syncIdentity,
    newConversation,
    showHistory,
    loadConversations,
    openConversation,
    removeConversation,
    attach,
    detach,
    send,
    stop,
    stopTask,
    changeWatch,
    stopSchedule,
    stopPolling,
    report,
    undoRemembered,
    updateDraft,
    pressProposal,
    priceProposal,
    reloadTurn,
    setPageOpener
  };
});
