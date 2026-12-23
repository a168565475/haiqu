import { computed, ref } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessage } from 'element-plus';
import { isCancel } from 'axios';
import { useIdentityOwnedStorage } from '@/composables/useIdentityOwnedStorage';
import type { TubeOrderDetail, TubePendingAction } from '@/types/tubeOutsourcing';

/** 本页的可变状态和待核对取消请求的本地记录 */
export function useOrderState() {
  const route = useRoute();
  const orderId = typeof route.params.id === 'string' ? route.params.id : '';
  /** 仓库从「委外管理」打开：办理发料和入库，不能取消、不看金额，接口要带仓库范围 */
  const warehouse = route.meta.outsourcingWorkspace === 'warehouse';
  const warehouseArgs: [true] | [] = warehouse ? [true] : [];
  const entryAction = typeof route.query.action === 'string' ? route.query.action : undefined;

  const detail = ref<TubeOrderDetail | null>(null);
  const loading = ref(false);
  const saving = ref(false);
  const readError = ref('');
  const readStatus = ref<number | undefined>();
  const storageError = ref(false);
  const storageReason = ref('本地请求记录无法安全读取或清理，已暂停新操作，请先核对原请求结果。');
  const pending = ref<TubePendingAction | null>(null);
  const dialog = ref<'' | 'cancel'>('');
  const cancellationRemark = ref('');

  /** 不参与渲染的过程标记 */
  const session = { pendingRaw: null as string | null, disposed: false, readSequence: 0 };

  const owned = useIdentityOwnedStorage({
    storage: 'local',
    key: uid => `tube-outsourcing-action:v1:${uid}:${orderId}`,
    legacyKeys: [`tube-outsourcing-action:v1:unknown:${orderId}`]
  });
  const identityBlocked = computed(() => !owned.isCurrent());

  /** 离开页面或换了账号之后才返回的结果一律不采用 */
  const alive = () => owned.isCurrent() && !session.disposed;
  const ignored = (cause: unknown) => isCancel(cause) || !alive();

  function warn(message: string) {
    if (!owned.isCurrent()) return;
    ElMessage.closeAll();
    ElMessage.warning({ message, duration: 4500 });
  }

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

  /** 只清除本页写下的那一条；别的页面换成了新记录时原样保留 */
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
      return true;
    } catch (cause) {
      if (isCancel(cause) || !owned.isCurrent()) return false;
      storageError.value = true;
      warn('业务结果已确认，但本地请求记录未能清理。请恢复浏览器存储后刷新页面。');
      return false;
    }
  }

  function showOrder(order: TubeOrderDetail) {
    detail.value = order;
    readError.value = '';
    readStatus.value = undefined;
    dialog.value = '';
  }

  return {
    orderId,
    warehouse,
    warehouseArgs,
    entryAction,
    detail,
    loading,
    saving,
    readError,
    readStatus,
    storageError,
    storageReason,
    pending,
    dialog,
    cancellationRemark,
    session,
    owned,
    identityBlocked,
    alive,
    ignored,
    warn,
    storageAvailable,
    clearPending,
    showOrder
  };
}

export type OrderState = ReturnType<typeof useOrderState>;
