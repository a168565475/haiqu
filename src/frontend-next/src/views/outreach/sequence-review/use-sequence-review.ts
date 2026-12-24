import { computed, inject, provide, reactive, ref, watch } from 'vue';
import type { InjectionKey } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessage } from 'element-plus';
import { fetchSequence, outreachErrorMessage } from '@/api/outreach';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { useAuthStore } from '@/stores/auth';
import type { LetterVariant, SequenceDetail, SequenceValueName, Versioned } from '@/types/outreach';
import { valueNames } from './letter-pieces';
import { useReviewActions } from './use-review-actions';

export type RunTask = () => Promise<Versioned<SequenceDetail>>;

/** 一组开发信的审核：读取、填空表单、改信，以及各种操作的提交 */
function useReviewState() {
  const route = useRoute();
  const auth = useAuthStore();
  const canView = computed(() => auth.hasPermission('outreach.view_sequence'));
  const canChange = computed(() => auth.hasPermission('outreach.change_sequence'));

  const loading = ref(false);
  const busy = ref('');
  const errorMessage = ref('');
  const saveError = ref('');
  const detail = ref<SequenceDetail | null>(null);
  const etag = ref('');
  const step = ref(1);
  const form = reactive<Record<SequenceValueName, string>>({
    brand: '',
    product_category: '',
    buyer_need: '',
    custom_paragraph: '',
    review_paragraph: ''
  });
  const variant = ref<LetterVariant>('STANDARD');
  const editing = ref(false);
  const letterForm = reactive({ subject: '', body: '' });

  const id = computed(() => String(route.params.id));
  const reviewing = computed(() => detail.value?.status === 'PENDING_REVIEW' && canChange.value);
  const generation = computed(() => detail.value?.generation);
  const draft = computed(() => detail.value?.drafts.find(item => item.step_number === step.value));
  const isSuper = computed(() => detail.value?.kind === 'SUPER');
  const editedLetters = computed(() => generation.value?.edited_letters ?? []);
  const dirty = computed(() => {
    if (!generation.value || isSuper.value) return false;
    const values = generation.value.values ?? {};
    return valueNames.some(name => form[name] !== (values[name] ?? '')) || variant.value !== generation.value.variant;
  });
  const letterDirty = computed(
    () => editing.value && (letterForm.subject !== draft.value?.subject || letterForm.body !== draft.value?.body)
  );
  useUnsavedChanges(() => dirty.value || letterDirty.value);

  function resetForm() {
    const values = generation.value?.values ?? {};
    valueNames.forEach(name => {
      form[name] = values[name] ?? '';
    });
    variant.value = generation.value?.variant ?? 'STANDARD';
  }

  function apply(result: Versioned<SequenceDetail>, keepForm = false) {
    detail.value = result.data;
    etag.value = result.etag ?? '';
    if (!keepForm) resetForm();
    if (!result.data.drafts.some(item => item.step_number === step.value)) step.value = 1;
  }

  async function load() {
    loading.value = true;
    errorMessage.value = '';
    try {
      apply(await fetchSequence(id.value));
    } catch (error) {
      // 刷新失败时保留页面上的内容，只提示原因
      const target = detail.value ? saveError : errorMessage;
      target.value = outreachErrorMessage(error);
    } finally {
      loading.value = false;
    }
  }

  /** 操作不改填空时，没保存的填空留在页面上（keepForm） */
  async function run(name: string, task: RunTask, { done, keepForm = false }: { done: string; keepForm?: boolean }) {
    if (busy.value) return false;
    busy.value = name;
    saveError.value = '';
    try {
      const result = await task();
      apply(result, keepForm && dirty.value);
      ElMessage.success(done);
      return true;
    } catch (error) {
      saveError.value = outreachErrorMessage(error);
      return false;
    } finally {
      busy.value = '';
    }
  }

  function reset() {
    resetForm();
    saveError.value = '';
  }

  function startEdit() {
    if (!draft.value) return;
    letterForm.subject = draft.value.subject;
    letterForm.body = draft.value.body;
    editing.value = true;
  }

  watch(step, () => {
    editing.value = false;
  });

  return {
    id,
    canView,
    canChange,
    loading,
    busy,
    errorMessage,
    saveError,
    detail,
    etag,
    step,
    form,
    variant,
    editing,
    letterForm,
    reviewing,
    generation,
    draft,
    isSuper,
    editedLetters,
    dirty,
    load,
    run,
    reset,
    startEdit
  };
}

export type ReviewState = ReturnType<typeof useReviewState>;

export function useSequenceReview() {
  const state = useReviewState();
  return { ...state, ...useReviewActions(state) };
}

export type SequenceReview = ReturnType<typeof useSequenceReview>;

const reviewKey: InjectionKey<SequenceReview> = Symbol('sequence-review');

export function provideSequenceReview(review: SequenceReview) {
  provide(reviewKey, review);
}

export function injectSequenceReview() {
  const review = inject(reviewKey);
  if (!review) throw new Error('审核组件只能用在开发信审核页内');
  return review;
}
