import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { isAxiosError } from 'axios';
import { fetchVersionedPurchaseGroup } from '@/api/purchaseGroups';
import { fetchInboundTaskDetail, fetchPurchaseOrderReadDetail } from '@/api/purchaseOrderReadDetail';
import { onPageReturn } from '@/composables/usePageActive';
import { apiErrorMessage } from '@/utils/api-error';
import { useAuthStore } from '@/stores/auth';
import { usePageTabsStore } from '@/stores/pageTabs';
import type { PurchaseOrderReadDetail } from '@/types/purchaseOrderReadDetail';

export type DetailTab = 'materials' | 'inbounds' | 'returns';

function loadErrorMessage(error: unknown, subject: string): string {
  // 编号格式不对时接口没有发出，抛出的是带原因的普通错误
  if (error instanceof Error && !isAxiosError(error)) return error.message;
  if (isAxiosError(error) && error.response?.status === 404) return `${subject}不存在或不在可查看范围内。`;
  return apiErrorMessage(error, {
    forbidden: `当前账号无权查看此${subject}。`,
    fallback: '明细加载失败，请重试。'
  });
}

/**
 * 采购订单明细（只读）：读取、权限、所属采购需求和返回位置。
 * 从「采购入库」进来时是仓库视角：先看入库记录、不带价格；任务直接收过料的，按整个生产任务读取。
 */
export function useOrderDetail() {
  const route = useRoute();
  const router = useRouter();
  const auth = useAuthStore();
  const pageTabs = usePageTabsStore();
  const can = (permission: string) => auth.user?.is_superuser === true || auth.hasPermission(permission);

  const fromInbound = computed(() => route.name === 'purchase-inbound-detail');
  const taskReceipts = computed(() => fromInbound.value && route.query.task_receipts === '1');
  const requestedTab = computed<DetailTab>(() => {
    if (!fromInbound.value) return 'materials';
    return taskReceipts.value && route.query.tab === 'returns' ? 'returns' : 'inbounds';
  });

  const order = ref<PurchaseOrderReadDetail | null>(null);
  const groupNumber = ref('');
  const groupError = ref('');
  const loading = ref(false);
  const errorMessage = ref('');
  const activeTab = ref<DetailTab>('materials');

  const packaging = computed(() => order.value?.purchase_scope === 'PACKAGING');
  const canRead = computed(() =>
    [
      'procurement.view_purchaseorder',
      'inventory.receive_material',
      'inventory.quality_confirm_material',
      'procurement.manage_packagingpurchase'
    ].some(can)
  );
  const canReadSheets = computed(() => {
    if (packaging.value) return can('procurement.manage_packagingpurchase');
    return (
      auth.user?.is_superuser === true ||
      auth.moduleCan('procurement.view_supplierpurchasesheet', 'procurement.view_purchaseorder')
    );
  });
  const canReadGroup = computed(() =>
    can(packaging.value ? 'procurement.manage_packagingpurchase' : 'procurement.view_purchaseorder')
  );
  /** 从采购需求来的批次返回需求；需求读不到时退回订单列表 */
  const returnsToGroup = computed(
    () => Boolean(order.value?.purchase_group_id) && canReadGroup.value && !groupError.value
  );

  let latest = 0;

  function fetchDetail(id: string) {
    if (taskReceipts.value) return fetchInboundTaskDetail(id);
    return fromInbound.value ? fetchPurchaseOrderReadDetail(id, { receiving: true }) : fetchPurchaseOrderReadDetail(id);
  }

  async function loadGroupNumber(id: string, request: number) {
    try {
      const result = await (packaging.value
        ? fetchVersionedPurchaseGroup(id, undefined, true)
        : fetchVersionedPurchaseGroup(id));
      if (request === latest) groupNumber.value = result.data.group_number;
    } catch {
      if (request === latest) groupError.value = '采购需求信息暂不可读，批次明细仍可查看。';
    }
  }

  async function load() {
    latest += 1;
    const request = latest;
    order.value = null;
    groupNumber.value = '';
    groupError.value = '';
    errorMessage.value = '';
    loading.value = false;
    if (!canRead.value) return;
    loading.value = true;
    try {
      const result = await fetchDetail(String(route.params.id || ''));
      if (request !== latest) return;
      order.value = result;
      const { purchase_group_id: groupId } = result;
      if (!taskReceipts.value && groupId && canReadGroup.value) loadGroupNumber(groupId, request);
      if (pageTabs.accountId === String(auth.user?.id)) {
        pageTabs.setTabTitle(route, fromInbound.value ? '采购入库明细' : '采购明细');
      }
    } catch (error) {
      if (request === latest) {
        errorMessage.value = loadErrorMessage(error, taskReceipts.value ? '任务入库记录' : '采购订单');
      }
    } finally {
      if (request === latest) loading.value = false;
    }
  }

  function backToList() {
    if (fromInbound.value) {
      router.push({ name: 'purchase-inbounds' });
      return;
    }
    const groupId = order.value?.purchase_group_id;
    if (!returnsToGroup.value || !groupId) {
      router.push({ name: 'purchase-orders', query: { view: 'orders' } });
      return;
    }
    const name = packaging.value ? 'packaging-purchase-detail' : 'purchase-group-detail';
    router.push({ name, params: { id: groupId } });
  }

  function openSheets() {
    if (!order.value || !canReadSheets.value) return;
    const scope = packaging.value ? { purchase_scope: 'PACKAGING' } : {};
    router.push({ name: 'supplier-purchase-sheets', query: { purchase_order_id: order.value.id, ...scope } });
  }

  watch(
    [() => route.params.id, canRead, fromInbound, taskReceipts],
    () => {
      activeTab.value = requestedTab.value;
      load();
    },
    { immediate: true }
  );
  watch(requestedTab, tab => {
    if (taskReceipts.value) activeTab.value = tab;
  });
  // 收货、质检后回到这一页要看到最新的入库记录；采购视角不自动刷新
  onPageReturn(() => {
    if (!fromInbound.value) return;
    if (requestedTab.value === 'returns') activeTab.value = 'returns';
    load();
  });
  onBeforeUnmount(() => {
    latest += 1;
  });

  return {
    fromInbound,
    taskReceipts,
    order,
    groupNumber,
    groupError,
    loading,
    errorMessage,
    activeTab,
    packaging,
    canRead,
    canReadSheets,
    returnsToGroup,
    load,
    backToList,
    openSheets
  };
}
