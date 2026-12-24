import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import {
  askAssistant,
  fetchAssistantMeta,
  fetchAssistantThread,
  fetchAssistantThreads,
  fetchInboundMail,
  fetchLeadCompanies,
  fetchLeadCompany,
  followUpAssistant,
  outreachErrorMessage
} from '@/api/outreach';
import { useAuthStore } from '@/stores/auth';
import type {
  AssistantAsk,
  AssistantMessage,
  AssistantMeta,
  AssistantThread,
  AssistantThreadDetail,
  LeadCompany,
  ReactivationInput
} from '@/types/outreach';
import { isBusy } from './assistant-display';
import { useQuestionDraft } from './use-question-draft';

export type AssistantTab = 'ask' | 'methods' | 'websites';

type CompanyOption = Pick<LeadCompany, 'id' | 'name'> & Partial<Pick<LeadCompany, 'country_code' | 'grade'>>;

const POLL_DELAY = 3000;
const DEFAULT_SCENARIO = 'inquiry';

/** 问助手：左侧对话记录，右侧新对话或正在看的对话。看哪一段对话以网址为准 */
export function useAssistant() {
  const auth = useAuthStore();
  const route = useRoute();
  const router = useRouter();
  const canView = computed(() => auth.hasPermission('outreach.view_assistantthread'));
  const canAsk = computed(() => auth.hasPermission('outreach.add_assistantthread'));

  const tab = ref<AssistantTab>('ask');
  const meta = ref<AssistantMeta | null>(null);
  const threads = ref<AssistantThread[]>([]);
  const active = ref<AssistantThreadDetail | null>(null);
  const loading = ref(false);
  const errorMessage = ref('');
  const answerList = ref<HTMLElement | null>(null);

  const scenarioId = ref(DEFAULT_SCENARIO);
  const companyId = ref('');
  const companyOptions = ref<CompanyOption[]>([]);
  const companyLoading = ref(false);
  const ask = useQuestionDraft();
  const follow = useQuestionDraft();

  let timer: number | undefined;
  /** 每次换对话加一，慢的旧请求回来后不能盖住新选的 */
  let current = 0;
  let companyRequest = 0;

  const scenarioMap = computed(() => Object.fromEntries((meta.value?.scenarios ?? []).map(item => [item.id, item])));
  const scenario = computed(() => scenarioMap.value[scenarioId.value]);
  const activeScenario = computed(() => (active.value ? scenarioMap.value[active.value.scenario] : undefined));
  /** 先选现在是什么情况，再从这种情况里选一条 */
  const situation = computed(() => scenario.value?.group ?? '');
  const situationItems = computed(() => (meta.value?.scenarios ?? []).filter(item => item.group === situation.value));
  const busy = computed(() => (active.value?.messages ?? []).some(message => isBusy(message.status)));
  const pasteFirst = computed(() => scenario.value?.need === 'PASTE');

  const text = (key: string) => {
    const value = route.query[key];
    return typeof value === 'string' ? value : '';
  };

  async function loadThreads() {
    threads.value = await fetchAssistantThreads();
  }

  function scrollToEnd() {
    nextTick(() => answerList.value?.scrollTo({ top: answerList.value.scrollHeight, behavior: 'smooth' }));
  }

  function schedule() {
    window.clearTimeout(timer);
    if (busy.value) timer = window.setTimeout(poll, POLL_DELAY);
  }

  async function poll() {
    const id = active.value?.id;
    if (!id) return;
    const request = current;
    try {
      const detail = await fetchAssistantThread(id);
      if (request !== current) return;
      active.value = detail;
      schedule();
      if (busy.value) return;
      scrollToEnd();
      await loadThreads();
    } catch (error) {
      if (request === current) ElMessage.error(outreachErrorMessage(error));
    }
  }

  async function openThread(id: string) {
    window.clearTimeout(timer);
    current += 1;
    const request = current;
    tab.value = 'ask';
    try {
      const detail = await fetchAssistantThread(id);
      if (request !== current) return;
      active.value = detail;
      follow.draft.use_web = false;
      scrollToEnd();
      schedule();
    } catch (error) {
      if (request === current) ElMessage.error(outreachErrorMessage(error));
    }
  }

  function selectThread(id: string) {
    if (text('thread') === id) openThread(id);
    else router.replace({ query: { thread: id } });
  }

  function closeThread() {
    window.clearTimeout(timer);
    current += 1;
    active.value = null;
    tab.value = 'ask';
  }

  function newThread() {
    closeThread();
    if (text('thread')) router.replace({ query: {} });
  }

  function pickScenario(id: string) {
    scenarioId.value = id;
    ask.draft.use_web = Boolean(scenarioMap.value[id]?.web);
    ask.draft.showPaste = scenarioMap.value[id]?.need === 'PASTE';
  }

  function pickSituation(group: string) {
    const first = meta.value?.scenarios.find(item => item.group === group);
    if (first && group !== situation.value) pickScenario(first.id);
  }

  async function searchCompanies(query: string) {
    companyRequest += 1;
    const request = companyRequest;
    companyLoading.value = true;
    try {
      const { data } = await fetchLeadCompanies({ q: query, page_size: 20 });
      if (request === companyRequest) companyOptions.value = data;
    } catch {
      if (request === companyRequest) companyOptions.value = [];
    } finally {
      if (request === companyRequest) companyLoading.value = false;
    }
  }

  /** 点选式的场景不写问题，填的内容由后端组成一段指令 */
  function submitReactivation(details: ReactivationInput) {
    return start({ scenario: 'reactivate', company_id: companyId.value || null, details });
  }

  async function submit() {
    if (ask.sending.value || ask.uploading.value) return;
    const { question, attachment, files, use_web: useWeb } = ask.draft;
    if (!question.trim() && !attachment.trim() && !companyId.value && !files.length) {
      ElMessage.warning('请写问题、粘贴资料或选一家公司');
      return;
    }
    await start({
      scenario: scenarioId.value,
      question,
      attachment,
      company_id: companyId.value || null,
      use_web: useWeb && Boolean(scenario.value?.web),
      file_ids: files.map(file => file.id)
    });
  }

  async function start(payload: AssistantAsk) {
    const thread = await ask.send(() => askAssistant(payload));
    if (!thread) return;
    current += 1;
    active.value = thread;
    router.replace({ query: { thread: thread.id } });
    // 等输入区收起后再清空，否则输入框会在消失后还去量高度而报错
    await nextTick();
    ask.clear();
    schedule();
    await refreshThreads();
  }

  async function submitFollowUp() {
    const thread = active.value;
    if (!thread || busy.value || follow.sending.value || follow.uploading.value) return;
    const { question, attachment, files, use_web } = follow.draft;
    if (!question.trim() && !attachment.trim() && !files.length) return;
    const request = current;
    const result = await follow.send(() =>
      followUpAssistant(thread.id, { question, attachment, use_web, file_ids: files.map(file => file.id) })
    );
    if (!result) return;
    follow.clear();
    follow.draft.showPaste = false;
    // 发送途中换看了别的对话，就不再跳回来
    if (request === current) {
      active.value = result;
      scrollToEnd();
      schedule();
    }
    await refreshThreads();
  }

  /** 问题已经发出去了，记录列表刷新失败只提示，不当成提问失败 */
  async function refreshThreads() {
    try {
      await loadThreads();
    } catch (error) {
      ElMessage.error(outreachErrorMessage(error));
    }
  }

  function retry(message: AssistantMessage) {
    Object.assign(follow.draft, {
      question: message.question,
      attachment: message.attachment,
      showPaste: Boolean(message.attachment),
      use_web: message.use_web
    });
  }

  async function fillCompany(id: string, request: number) {
    companyId.value = id;
    try {
      const company = await fetchLeadCompany(id);
      if (request === current) companyOptions.value = [company];
    } catch {
      if (request === current) companyId.value = '';
    }
  }

  async function fillInbound(id: string, request: number) {
    try {
      const { data: mail } = await fetchInboundMail(id);
      if (request !== current) return;
      pickScenario('inquiry');
      ask.draft.attachment =
        `From: ${mail.from_name} <${mail.from_address}>\nSubject: ${mail.subject}\n\n${mail.text_body}`.trim();
      ask.draft.showPaste = true;
      if (mail.company_id) {
        companyId.value = mail.company_id;
        companyOptions.value = [{ id: mail.company_id, name: mail.company_name }];
      }
      ask.draft.question = '这封来信怎么回？';
    } catch (error) {
      if (request === current) ElMessage.error(outreachErrorMessage(error));
    }
  }

  /** 从客户的“AI 背调”、来信的“回复建议”跳过来时预填 */
  async function prefill() {
    // 上一次留下的问题和客户不能混进这一次
    ask.clear();
    companyId.value = '';
    pickScenario(scenarioMap.value[text('scenario')] ? text('scenario') : DEFAULT_SCENARIO);
    const request = current;
    const inbound = text('inbound');
    if (text('company')) await fillCompany(text('company'), request);
    if (inbound && request === current) await fillInbound(inbound, request);
  }

  async function applyEntry() {
    if (text('thread')) {
      if (active.value?.id !== text('thread')) await openThread(text('thread'));
      return;
    }
    closeThread();
    if (['scenario', 'company', 'inbound'].some(text)) await prefill();
  }

  async function load() {
    loading.value = true;
    errorMessage.value = '';
    try {
      meta.value = await fetchAssistantMeta();
      pickScenario(scenarioId.value);
      await loadThreads();
      await applyEntry();
    } catch (error) {
      errorMessage.value = outreachErrorMessage(error);
    } finally {
      loading.value = false;
    }
  }

  watch(
    () => ['thread', 'scenario', 'company', 'inbound'].map(text).join('\n'),
    () => {
      if (meta.value) applyEntry();
    }
  );
  onMounted(() => {
    if (canView.value) load();
  });
  onBeforeUnmount(() => {
    window.clearTimeout(timer);
    current += 1;
  });

  return {
    canView,
    canAsk,
    tab,
    meta,
    threads,
    active,
    loading,
    errorMessage,
    answerList,
    scenarioId,
    companyId,
    companyOptions,
    companyLoading,
    ask,
    follow,
    scenarioMap,
    scenario,
    activeScenario,
    situation,
    situationItems,
    busy,
    pasteFirst,
    load,
    selectThread,
    newThread,
    pickScenario,
    pickSituation,
    searchCompanies,
    submit,
    submitReactivation,
    submitFollowUp,
    retry
  };
}

export type AssistantState = ReturnType<typeof useAssistant>;
