import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue';
import { fetchSamples } from '@/api/samples';
import { fetchWageSchemes } from '@/api/workshopReporting';
import { useAuthStore } from '@/stores/auth';
import type { SampleListSummary } from '@/types/sample';
import type { WageScheme } from '@/types/workshopReporting';
import { isForbiddenError } from './use-dashboard';

type LoadState = 'loading' | 'ready' | 'forbidden' | 'error';
const FIRST_PAGE = { page: 1, page_size: 5, ordering: 'created_at' } as const;

/** 总览里的两件待审事项：打样待确认和工价待审批，各自读取、互不影响 */
export function useTodo(refreshKey: () => string) {
  const auth = useAuthStore();
  const sampleState = ref<LoadState>('loading');
  const wageState = ref<LoadState>('loading');
  const samples = shallowRef<SampleListSummary[]>([]);
  const wages = shallowRef<WageScheme[]>([]);
  const sampleChecked = ref(0);
  const sampleHasMore = ref(false);
  const wageTotal = ref<number | null>(null);
  let controller: AbortController | undefined;

  const canRead = (permission: string) =>
    auth.user?.employee?.status === 'ACTIVE' && (auth.user.is_superuser || auth.hasPermission(permission));
  const canReadSamples = computed(
    () => canRead('samples.view_samplerequest') && canRead('samples.review_sample_application')
  );
  const canReadWages = computed(() => canRead('workshop_reporting.view_wagescheme'));
  const loading = computed(() => sampleState.value === 'loading' || wageState.value === 'loading');

  const failureState = (error: unknown): LoadState => (isForbiddenError(error) ? 'forbidden' : 'error');

  async function loadSamples(signal: AbortSignal) {
    try {
      const { data, meta } = await fetchSamples({ ...FIRST_PAGE, status: 'DIRECTOR_REVIEW' }, signal);
      if (signal.aborted) return;
      sampleChecked.value = data.length;
      sampleHasMore.value = meta.total > data.length;
      // 看得到不等于能审核，只列服务端逐条确认可以审核的申请
      samples.value = data.filter(
        row => row.status === 'DIRECTOR_REVIEW' && row.application_actions?.can_director_review === true
      );
      sampleState.value = 'ready';
    } catch (error) {
      if (!signal.aborted) sampleState.value = failureState(error);
    }
  }

  async function loadWages(signal: AbortSignal) {
    try {
      const { data, meta } = await fetchWageSchemes({ ...FIRST_PAGE, status: 'PENDING_APPROVAL' }, signal);
      if (signal.aborted) return;
      wages.value = data.filter(row => row.status === 'PENDING_APPROVAL');
      wageTotal.value = meta.total;
      wageState.value = 'ready';
    } catch (error) {
      if (!signal.aborted) wageState.value = failureState(error);
    }
  }

  function reload() {
    controller?.abort();
    const request = new AbortController();
    controller = request;
    samples.value = [];
    wages.value = [];
    sampleChecked.value = 0;
    sampleHasMore.value = false;
    wageTotal.value = null;
    sampleState.value = canReadSamples.value ? 'loading' : 'forbidden';
    wageState.value = canReadWages.value ? 'loading' : 'forbidden';
    if (canReadSamples.value) loadSamples(request.signal);
    if (canReadWages.value) loadWages(request.signal);
  }

  // 权限版本、员工状态或账号变了要立即清空，迟到的响应不能把旧内容带回来
  watch(() => [refreshKey(), JSON.stringify(auth.user)], reload, { immediate: true, flush: 'sync' });
  onBeforeUnmount(() => controller?.abort());

  return {
    sampleState,
    wageState,
    samples,
    wages,
    sampleChecked,
    sampleHasMore,
    wageTotal,
    loading,
    reload
  };
}
