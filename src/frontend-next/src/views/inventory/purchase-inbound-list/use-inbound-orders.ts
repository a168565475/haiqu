import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { fetchProcurementInboundOrders } from '@/api/inventory';
import { onPageReturn } from '@/composables/usePageActive';
import { apiErrorMessage } from '@/utils/api-error';
import { guideState } from '@/components/guide/guide-start';
import { useAuthStore } from '@/stores/auth';
import type { ProcurementInboundOrder } from '@/types/inventory';
import { acceptsReceiving, filterByStatus, statusOptions } from './inbound-order';

export function useInboundOrders() {
  const auth = useAuthStore();
  const route = useRoute();
  const router = useRouter();
  const allowed = (permission: string) => auth.user?.is_superuser === true || auth.hasPermission(permission);
  const canReceive = computed(() => allowed('inventory.receive_material'));
  const canView = computed(() => canReceive.value || allowed('inventory.quality_confirm_material'));

  const directPicker = ref(false);
  const rows = ref<ProcurementInboundOrder[]>([]);
  const loading = ref(false);
  const listReady = ref(false);
  const loadError = ref('');
  /** 从仓库工作台点“去收货”进来时，直接定位到那张采购单 */
  const located = () => (typeof route.query.q === 'string' ? route.query.q : '');
  const keyword = ref(located());
  /** 菜单上有角标时，带着“采购单没收齐”进来 */
  const requestedStatus = () => statusOptions.find(item => item.value === route.query.status)?.value ?? '';
  const workflowStatus = ref(requestedStatus());
  let latest = 0;

  const filteredRows = computed(() => filterByStatus(rows.value, workflowStatus.value));

  async function loadRows() {
    if (!canView.value) return;
    latest += 1;
    const request = latest;
    loading.value = true;
    loadError.value = '';
    try {
      const result = await fetchProcurementInboundOrders({ q: keyword.value.trim() || undefined });
      if (request !== latest) return;
      rows.value = result;
      listReady.value = true;
    } catch (cause) {
      if (request !== latest) return;
      rows.value = [];
      listReady.value = false;
      loadError.value = apiErrorMessage(cause, { fallback: '采购入库列表加载失败，请重试。' });
    } finally {
      if (request === latest) loading.value = false;
    }
  }

  function reset() {
    keyword.value = '';
    workflowStatus.value = '';
    return loadRows();
  }

  function canOpenReceiving(row: ProcurementInboundOrder): boolean {
    return canReceive.value && acceptsReceiving(row);
  }

  function openDetails(row: ProcurementInboundOrder, tab?: 'returns') {
    const query = { task_receipts: '1', ...(tab ? { tab } : {}) };
    router.push({ name: 'purchase-inbound-detail', params: { id: row.id }, ...(row.task_receipts ? { query } : {}) });
  }

  function openReturns(row: ProcurementInboundOrder) {
    if (row.task_receipts) {
      openDetails(row, 'returns');
      return;
    }
    router.push({ name: 'purchase-returns', query: { purchase_order_id: row.id, from: 'inbound' } });
  }

  function openReceiving(row: ProcurementInboundOrder, section?: string, guided = false) {
    if (!canOpenReceiving(row)) return;
    const state = guided ? { state: guideState } : {};
    if (row.task_receipts) {
      // 生产任务按任务收：各类材料在一张表上，进去再选是哪家送的货
      router.push({ name: 'material-purchase-direct-inbound', params: { taskId: row.id }, ...state });
      return;
    }
    const query = section ? { query: { material_section: section } } : {};
    router.push({ name: 'material-purchase-inbound', params: { purchaseOrderId: row.id }, ...query, ...state });
  }

  /** 点行去办最常办的事：还有供应商没到齐的任务单、没收完的打样单直接去收货，其余看详情 */
  function rowClicked(row: ProcurementInboundOrder) {
    const waiting = row.task_receipts ? Boolean(row.pending_suppliers?.length) : row.source_type === 'SAMPLE';
    if (waiting && row.workflow_status !== 'COMPLETED' && canOpenReceiving(row)) openReceiving(row);
    else openDetails(row);
  }

  function runAction(row: ProcurementInboundOrder, key: string) {
    const [action, section] = key.split(':');
    if (action === 'receive') openReceiving(row, section);
    else if (action === 'returns') openReturns(row);
    else openDetails(row);
  }

  watch(located, value => {
    if (!value) return;
    keyword.value = value;
    workflowStatus.value = '';
    loadRows();
  });
  watch(requestedStatus, value => {
    if (value) workflowStatus.value = value;
  });
  onMounted(loadRows);
  onPageReturn(loadRows);
  onBeforeUnmount(() => {
    latest += 1;
  });

  return {
    canReceive,
    canView,
    directPicker,
    rows,
    filteredRows,
    loading,
    listReady,
    loadError,
    keyword,
    workflowStatus,
    loadRows,
    reset,
    canOpenReceiving,
    openDetails,
    openReturns,
    openReceiving,
    rowClicked,
    runAction
  };
}
