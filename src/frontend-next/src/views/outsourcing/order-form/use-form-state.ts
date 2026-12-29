import { computed, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import type { SelectInstance } from 'element-plus';
import { ElMessage } from 'element-plus';
import { isCancel } from 'axios';
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage';
import { useAuthStore } from '@/stores/auth';
import type { TubeOptions, TubePendingOrderInput, TubeSourceContext, TubeSourceKind } from '@/types/tubeOutsourcing';
import { planEntry } from './plan-entry';
import type { ChangeKind, PlanEntry, ProductDraft, ProductSourceError } from './plan-types';

function todayText() {
  const today = new Date();
  const month = String(today.getMonth() + 1).padStart(2, '0');
  return `${today.getFullYear()}-${month}-${String(today.getDate()).padStart(2, '0')}`;
}

/** 本页的全部可变状态、待核对请求的本地记录，以及由它们得出的锁定条件 */
export function useFormState() {
  const auth = useAuthStore();
  const router = useRouter();
  const route = useRoute();
  const entry = planEntry(route.name, route.query.category);

  const options = ref<TubeOptions | null>(null);
  const context = ref<TubeSourceContext | null>(null);
  const taskId = ref('');
  const productId = ref('');
  const source = ref<TubeSourceKind>(entry.cutting ? 'CUTTING' : 'METAL');
  const rows = ref<PlanEntry[]>([]);
  const productIds = ref<string[]>([]);
  const productDrafts = ref(new Map<string, ProductDraft>());
  const proposedProductIds = ref<string[]>([]);
  const productRequests = ref(new Map<string, symbol>());
  const productSourceErrors = ref(new Map<string, ProductSourceError>());
  const activeMaterial = ref<'tube' | 'hardware'>('tube');
  const sendDate = ref(todayText());
  const returnDate = ref('');
  const defaultFactory = ref('');
  const remark = ref('');

  const loading = ref(false);
  const singleSourceLoading = ref(false);
  const saving = ref(false);
  const error = ref('');
  const dialog = ref<'' | 'change' | 'removeProducts' | 'confirm'>('');
  const pendingChange = ref<{ kind: ChangeKind; value: string } | null>(null);
  const pending = ref<TubePendingOrderInput | null>(null);
  /** 保存成功的单号；引导据此收尾 */
  const savedOrder = ref('');
  const storageError = ref(false);
  const storageReason = ref('本地请求记录无法安全读取或清理，已暂停新建，请先核对原请求结果。');

  const taskSelect = ref<SelectInstance>();
  const productSelect = ref<SelectInstance>();
  const returnDateField = ref<HTMLLabelElement>();
  const planWorkspace = ref<HTMLElement>();
  const setTaskSelect = (element: unknown) => {
    taskSelect.value = (element ?? undefined) as SelectInstance | undefined;
  };
  const setProductSelect = (element: unknown) => {
    productSelect.value = (element ?? undefined) as SelectInstance | undefined;
  };
  const setReturnDateField = (element: unknown) => {
    returnDateField.value = (element ?? undefined) as HTMLLabelElement | undefined;
  };
  const setPlanWorkspace = (element: unknown) => {
    planWorkspace.value = (element ?? undefined) as HTMLElement | undefined;
  };

  /** 不参与渲染的过程标记 */
  const session = {
    pendingRaw: null as string | null,
    sourceRequest: 0,
    disposed: false,
    openProductAfterClose: false
  };

  const owned = useIdentityOwnedStorage({
    storage: 'local',
    key: uid => `tube-outsourcing-pending:v1:${uid}${entry.pendingScope}`,
    legacyKeys: [`tube-outsourcing-pending:v1:unknown${entry.pendingScope}`]
  });

  // 独立外发单已停用：新建一律为委外总单；旧版非总单的待核对请求只按原编号查询，不再重放。
  const legacyRequest = computed(() => pending.value !== null && pending.value.is_plan !== true);
  const identityBlocked = computed(() => !owned.isCurrent());
  const sourceLoading = computed(() => singleSourceLoading.value || productRequests.value.size > 0);
  const canCreate = computed(() =>
    Boolean(
      auth.user?.is_superuser ||
      auth.hasPermission(entry.printEntry ? 'outsourcing.manage_cutpieceprinting' : 'outsourcing.add_outsourcingorder')
    )
  );
  const formLocked = computed(
    () => identityBlocked.value || loading.value || saving.value || Boolean(pending.value) || storageError.value
  );
  const locked = computed(() => formLocked.value || sourceLoading.value);

  const warn = (message: string) => {
    if (owned.isCurrent()) ElMessage.warning({ message, grouping: true, duration: 4000 });
  };

  function storageAvailable(): boolean {
    if (!owned.isCurrent()) return false;
    try {
      if (!owned.legacyExists()) return true;
      storageReason.value =
        '发现身份不明的历史待核对请求，已原样隔离并暂停提交。请人工核对原业务结果，不能将其归入当前账号。';
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent()) return false;
      storageReason.value = '浏览器本地存储不可用，已暂停提交。请恢复存储后核对原请求。';
    }
    storageError.value = true;
    return false;
  }

  function clearPending(): boolean {
    if (!owned.isCurrent()) return false;
    try {
      if (session.pendingRaw === null || !owned.removeIfUnchanged(session.pendingRaw)) {
        storageError.value = true;
        storageReason.value = '本地待核对记录已被其他页面更新，未清理新记录。请刷新后人工核对原请求。';
        warn(storageReason.value);
        return false;
      }
      pending.value = null;
      session.pendingRaw = null;
      activeMaterial.value = 'tube';
      return true;
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent()) return false;
      storageError.value = true;
      warn('单据状态已确认，但本地请求记录未能清理。请恢复浏览器存储后刷新页面。');
      return false;
    }
  }

  return {
    router,
    route,
    entry,
    owned,
    session,
    options,
    context,
    taskId,
    productId,
    source,
    rows,
    productIds,
    productDrafts,
    proposedProductIds,
    productRequests,
    productSourceErrors,
    activeMaterial,
    sendDate,
    returnDate,
    defaultFactory,
    remark,
    loading,
    singleSourceLoading,
    saving,
    error,
    dialog,
    pendingChange,
    pending,
    savedOrder,
    storageError,
    storageReason,
    taskSelect,
    productSelect,
    returnDateField,
    planWorkspace,
    setTaskSelect,
    setProductSelect,
    setReturnDateField,
    setPlanWorkspace,
    legacyRequest,
    identityBlocked,
    sourceLoading,
    canCreate,
    formLocked,
    locked,
    warn,
    storageAvailable,
    clearPending
  };
}

export type FormState = ReturnType<typeof useFormState>;
