import { computed, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  approveWageScheme,
  fetchWageScheme,
  returnWageScheme,
  submitWageScheme,
  withdrawWageScheme
} from '@/api/workshopReporting';
import { useAuthStore } from '@/stores/auth';
import type { Versioned, WageScheme } from '@/types/workshopReporting';
import { wageActionError } from '../wage-list/scheme-display';

const CHANGE_PERMISSION = 'workshop_reporting.change_wagescheme';

/** 工价方案的审批页：读取、提交、撤回修改、批准和退回 */
export function useWageDetail() {
  const route = useRoute();
  const router = useRouter();
  const auth = useAuthStore();

  const scheme = ref<WageScheme | null>(null);
  const etag = ref('');
  const loading = ref(true);
  const loadError = ref('');
  const acting = ref(false);

  const schemeId = () => String(route.params.schemeId);
  const allowed = (permission: string) => Boolean(auth.user?.is_superuser) || auth.hasPermission(permission);
  const canChange = computed(() => allowed(CHANGE_PERMISSION));
  const canSubmit = computed(() => allowed('workshop_reporting.submit_wagescheme'));
  const canApprove = computed(() => allowed('workshop_reporting.approve_wagescheme'));

  /** 草稿只能由申请人、撤回人或有全模块修改授权的人改；车间授权不包括他人的草稿 */
  const ownsDraft = computed(() => {
    const { user } = auth;
    if (user?.is_superuser || scheme.value?.withdrawn_by_me) return true;
    if (scheme.value?.created_by_id === user?.employee?.id) return true;
    const scopes = user?.effective_access?.actions[CHANGE_PERMISSION]?.scopes ?? [];
    return scopes.some(scope => scope === 'MODULE' || scope === 'ALL');
  });

  const isDraft = computed(() => scheme.value?.status === 'DRAFT' || scheme.value?.status === 'RETURNED');
  const showWithdraw = computed(() => Boolean(scheme.value?.can_withdraw));
  const showEdit = computed(() => isDraft.value && canChange.value && ownsDraft.value);
  const showChange = computed(() => Boolean(scheme.value?.can_create_change) && canChange.value && canSubmit.value);
  const showSubmit = computed(() => isDraft.value && canSubmit.value);
  const showApproval = computed(() => scheme.value?.status === 'PENDING_APPROVAL' && canApprove.value);

  function apply(result: Versioned<WageScheme>) {
    scheme.value = result.data;
    etag.value = result.etag;
  }

  async function load() {
    loading.value = true;
    loadError.value = '';
    try {
      apply(await fetchWageScheme(schemeId()));
    } catch (error) {
      loadError.value = wageActionError(error);
    } finally {
      loading.value = false;
    }
  }

  const openChange = (id: string) => router.push({ name: 'wage-scheme-change', params: { schemeId: id } });

  async function submit() {
    acting.value = true;
    try {
      apply(await submitWageScheme(schemeId(), etag.value));
      ElMessage.success('已提交厂长审批。');
    } catch (error) {
      ElMessage.error(wageActionError(error));
    } finally {
      acting.value = false;
    }
  }

  async function withdraw() {
    const current = scheme.value;
    if (!current?.can_withdraw || acting.value) return;
    acting.value = true;
    try {
      const result = await withdrawWageScheme(current.id, etag.value);
      apply(result);
      await openChange(result.data.id);
    } catch (error) {
      ElMessage.error(wageActionError(error));
    } finally {
      acting.value = false;
    }
  }

  function reportFailure(error: unknown) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(wageActionError(error));
  }

  async function approve() {
    try {
      await ElMessageBox.confirm('确认批准当前工价方案？系统将自动确定生效日期。', '批准工价方案', {
        confirmButtonText: '确认',
        cancelButtonText: '取消',
        closeOnClickModal: false
      });
      acting.value = true;
      const result = await approveWageScheme(schemeId(), etag.value);
      apply(result);
      ElMessage.success('方案已批准。');
      await router.push({ name: 'wage-schemes', query: { detail: result.data.id } });
    } catch (error) {
      reportFailure(error);
    } finally {
      acting.value = false;
    }
  }

  async function returnBack() {
    try {
      const { value } = await ElMessageBox.prompt('请填写退回原因。', '退回工价方案', {
        inputPattern: /\S{2,}/,
        inputErrorMessage: '至少填写 2 个字符。'
      });
      acting.value = true;
      apply(await returnWageScheme(schemeId(), etag.value, value));
      ElMessage.success('方案已退回。');
    } catch (error) {
      reportFailure(error);
    } finally {
      acting.value = false;
    }
  }

  return {
    scheme,
    loading,
    loadError,
    acting,
    showWithdraw,
    showEdit,
    showChange,
    showSubmit,
    showApproval,
    load,
    openChange,
    submit,
    withdraw,
    approve,
    returnBack
  };
}
