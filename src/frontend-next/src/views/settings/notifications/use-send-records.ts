import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { isAxiosError } from 'axios';
import { getNotificationSendRecords, notificationSendRecordsError } from '@/api/notifications';
import type {
  NotificationChannelStatus,
  NotificationRecordSource,
  NotificationSendRecord
} from '@/types/notifications';
import { useAuthStore } from '@/stores/auth';
import { sourceLabels, statusesFor } from './record-text';

export const RECORD_PAGE_SIZE = 20;

/** 发送记录：三种来源各有权限，权限一变就清空，旧请求不能写回来 */
export function useSendRecords() {
  const auth = useAuthStore();
  const sources = computed(() => {
    if (!auth.isAuthenticated || auth.waitingForRole) return [];
    const notifications = auth.managementCan('access_control.manage_notifications');
    const wecom = auth.managementCan('access_control.manage_wecom');
    const allowed: Record<NotificationRecordSource, boolean> = {
      BUSINESS: notifications,
      RULE_PREVIEW: notifications && wecom && auth.user?.is_superuser === true,
      MESSAGE_TEST: wecom
    };
    return (Object.keys(allowed) as NotificationRecordSource[])
      .filter(value => allowed[value])
      .map(value => ({ value, label: sourceLabels[value] }));
  });
  const identity = computed(() =>
    JSON.stringify([
      auth.isAuthenticated,
      auth.waitingForRole,
      auth.user?.id,
      auth.user?.username,
      auth.user?.is_superuser,
      auth.user?.employee,
      auth.user?.permissions,
      auth.user?.effective_access
    ])
  );
  const source = ref<NotificationRecordSource | null>(null);
  const status = ref<NotificationChannelStatus | ''>('');
  const rows = ref<NotificationSendRecord[]>([]);
  const count = ref<number | null>(null);
  const page = ref(1);
  const loading = ref(false);
  const loadError = ref('');
  const forbidden = ref(false);
  const selected = ref<NotificationSendRecord>();
  const detailVisible = ref(false);
  const allowed = computed(() => sources.value.some(item => item.value === source.value));
  const statusOptions = computed(() => statusesFor(source.value));
  let request: AbortController | undefined;

  function clearRecords() {
    request?.abort();
    request = undefined;
    rows.value = [];
    count.value = null;
    loading.value = false;
    loadError.value = '';
    selected.value = undefined;
    detailVisible.value = false;
  }

  async function loadRecords(nextPage = 1) {
    if (!source.value || !allowed.value || forbidden.value) return;
    clearRecords();
    page.value = nextPage;
    const controller = new AbortController();
    request = controller;
    loading.value = true;
    try {
      const params = {
        source: source.value,
        page: nextPage,
        page_size: RECORD_PAGE_SIZE,
        ...(status.value ? { status: status.value } : {})
      };
      const result = await getNotificationSendRecords(params, controller.signal);
      if (request !== controller || !allowed.value) return;
      rows.value = result.data;
      count.value = result.count;
      page.value = result.page;
    } catch (error) {
      if (request !== controller || !allowed.value) return;
      forbidden.value = isAxiosError(error) && [401, 403].includes(error.response?.status || 0);
      loadError.value = notificationSendRecordsError(error);
    } finally {
      if (request === controller) loading.value = false;
    }
  }

  function selectSource(value: NotificationRecordSource) {
    if (source.value === value) return;
    status.value = '';
    source.value = value;
  }

  function openDetail(row: NotificationSendRecord) {
    if (!allowed.value || forbidden.value || loading.value) return;
    selected.value = row;
    detailVisible.value = true;
  }

  watch([source, status], ([nextSource], [previousSource]) => {
    if (nextSource !== previousSource) forbidden.value = false;
    loadRecords(1);
  });
  watch(
    identity,
    () => {
      clearRecords();
      forbidden.value = false;
      page.value = 1;
      const first = sources.value[0]?.value || null;
      const changed = source.value !== first || status.value !== '';
      source.value = first;
      status.value = '';
      if (!changed && first) loadRecords(1);
    },
    { immediate: true, flush: 'sync' }
  );
  onBeforeUnmount(clearRecords);

  return {
    sources,
    source,
    status,
    statusOptions,
    rows,
    count,
    page,
    loading,
    loadError,
    forbidden,
    allowed,
    selected,
    detailVisible,
    loadRecords,
    selectSource,
    openDetail
  };
}
