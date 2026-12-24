import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import {
  fetchSuperLetter,
  findSuperPains,
  outreachErrorMessage,
  readSuperSentence,
  startSuperLetter
} from '@/api/outreach';
import type { SuperLetterInput, SuperLetterPage, SuperPainList } from '@/types/outreach';

const POLL_DELAY = 4000;
/** 痛点单选里「自己写」的值 */
export const OWN_PAIN = -1;

/** 超级开发信的指令窗口：读选项、后台找痛点、认业务员打的一句话、提交 */
export function useSuperLetter(companyId: string, contactId: string) {
  const page = ref<SuperLetterPage | null>(null);
  const loading = ref(true);
  const busy = ref('');
  const failure = ref('');
  const sentence = ref('');
  const form = reactive({
    pain: OWN_PAIN,
    own_pain: '',
    product: '',
    second_product: '',
    model: 'SINGLE',
    hook: 'LOW_MOQ',
    tone: '',
    follow_up: 'POSTER',
    wait_days: 3,
    note: ''
  });
  let timer: number | undefined;
  let closed = false;
  let touched = false;

  const pains = computed(() => page.value?.pains.items ?? []);
  const finding = computed(() => ['PENDING', 'RUNNING'].includes(page.value?.pains.status ?? ''));
  const product = computed(() => page.value?.products.find(item => item.value === form.product));
  /** 没有照片的产品做不了海报，第 2 封发文字 */
  const followUp = computed(() => (product.value && !product.value.has_photo ? 'TEXT' : form.follow_up));
  const ready = computed(() => {
    const pain = form.pain === OWN_PAIN ? form.own_pain.trim() : pains.value[form.pain];
    const second = form.model !== 'COMBO' || (form.second_product !== '' && form.second_product !== form.product);
    return Boolean(pain && form.product && second && !page.value?.blocked_reason);
  });

  /** 选了痛点，就换成能接住它的产品 */
  function choosePain(index: number) {
    touched = true;
    form.pain = index;
    const wanted = pains.value[index]?.product;
    if (wanted) form.product = wanted;
  }

  function applyPains(next: SuperPainList) {
    if (closed || !page.value) return;
    page.value.pains = next;
    window.clearTimeout(timer);
    if (finding.value) timer = window.setTimeout(load, POLL_DELAY);
    else if (!touched && next.items.length) {
      choosePain(0);
      touched = false;
    }
  }

  async function load() {
    try {
      const next = await fetchSuperLetter(companyId, contactId);
      if (closed) return;
      const first = !page.value;
      page.value = next;
      if (first) form.tone = next.tone;
      applyPains(next.pains);
      if (first && !next.blocked_reason && !next.pains.status) await findPains();
    } catch (error) {
      if (!closed) failure.value = outreachErrorMessage(error);
    } finally {
      loading.value = false;
    }
  }

  async function run<T>(name: string, task: () => Promise<T>): Promise<T | undefined> {
    busy.value = name;
    failure.value = '';
    try {
      return await task();
    } catch (error) {
      failure.value = outreachErrorMessage(error);
      return undefined;
    } finally {
      busy.value = '';
    }
  }

  async function findPains(force = false) {
    const next = await run('pains', () => findSuperPains(companyId, force));
    if (next) applyPains(next);
  }

  /** 认出来的填进表单，没说到的保留原来选的 */
  async function fillFromSentence() {
    const found = await run('sentence', () => readSuperSentence(companyId, sentence.value.trim()));
    if (!found) return;
    const { pain, own_pain: own, ...rest } = found;
    if (typeof pain === 'number') choosePain(pain);
    else if (own) Object.assign(form, { pain: OWN_PAIN, own_pain: own });
    touched = true;
    Object.assign(form, rest);
  }

  async function submit(): Promise<boolean> {
    const own = form.pain === OWN_PAIN;
    const payload: SuperLetterInput = {
      ...form,
      pain: own ? null : form.pain,
      own_pain: own ? form.own_pain.trim() : '',
      second_product: form.model === 'COMBO' ? form.second_product : '',
      follow_up: followUp.value
    };
    const message = await run('start', () => startSuperLetter(companyId, contactId, payload));
    if (message) ElMessage.success(message);
    return Boolean(message);
  }

  onMounted(load);
  onBeforeUnmount(() => {
    closed = true;
    window.clearTimeout(timer);
  });

  return {
    page,
    loading,
    busy,
    failure,
    form,
    sentence,
    pains,
    finding,
    product,
    followUp,
    ready,
    choosePain,
    findPains,
    fillFromSentence,
    submit
  };
}
