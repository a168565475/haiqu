import { computed, h, onBeforeUnmount, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  confirmVersionedPurchaseOrder,
  fetchPurchaseOrderSupplierOptions,
  fetchVersionedPurchaseOrder,
  updatePurchaseOrder
} from '@/api/purchaseOrders';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { useAuthStore } from '@/stores/auth';
import type { PurchaseOrderDetail, PurchaseOrderOptions, VersionedPurchaseOrder } from '@/types/purchaseOrder';
import { formatScaled } from '../purchaseAmounts';
import { confirmationErrors, nothingToBuyMessage, purchasedLines, toEditableOrder, updatePayload } from './order-draft';
import { orderErrorMessage } from './order-error';
import { amountScaled, isMeterPipeLine, pipeMeterError } from './order-line';
import { useSetPricing } from './use-set-pricing';

/** 内容多时列表自己滚动，窗口按钮始终可见 */
const errorListStyle = {
  maxHeight: 'min(50dvh, 360px)',
  marginTop: '8px',
  paddingLeft: '20px',
  listStyle: 'disc',
  overflowY: 'auto'
} as const;

function showProblems(problems: string[]) {
  return ElMessageBox.alert(
    h('div', [
      h('p', `还有 ${problems.length} 项内容需要处理：`),
      h(
        'ul',
        { style: errorListStyle },
        problems.map(message => h('li', message))
      )
    ]),
    '请完善采购信息',
    { type: 'warning', confirmButtonText: '知道了' }
  ).catch(() => undefined);
}

export function useOrderConfirm() {
  const auth = useAuthStore();
  const route = useRoute();
  const router = useRouter();
  const canEdit = computed(() => auth.moduleCan('procurement.change_purchaseorder', 'procurement.add_purchaseorder'));
  const canSubmit = computed(() => auth.hasPermission('procurement.submit_purchaseorder'));

  const loading = ref(false);
  const saving = ref(false);
  const confirming = ref(false);
  const loadError = ref('');
  const order = ref<PurchaseOrderDetail | null>(null);
  const etag = ref('');
  const options = ref<Pick<PurchaseOrderOptions, 'suppliers'> | null>(null);
  const optionsLoading = ref(false);
  const optionsReady = ref(false);
  const optionsError = ref('');
  let orderRequestId = 0;
  let optionsRequestId = 0;

  const setPricing = useSetPricing(order, () => orderRequestId);
  const { markSaved } = useUnsavedChanges(
    () => order.value,
    () => Boolean(order.value)
  );

  const linesToBuy = computed(() => (order.value ? purchasedLines(order.value) : []));
  const supplierCount = computed(() => new Set(linesToBuy.value.map(line => line.supplier_id).filter(Boolean)).size);
  const totalScaled = computed(() => linesToBuy.value.reduce((sum, line) => sum + (amountScaled(line) ?? 0n), 0n));
  const totalAmount = computed(() => `¥ ${formatScaled(totalScaled.value)}`);
  const ready = computed(() => canEdit.value && !loading.value && optionsReady.value);
  const canSave = computed(() => ready.value && !confirming.value);
  const canConfirm = computed(
    () => ready.value && !saving.value && (order.value?.status !== 'DRAFT' || canSubmit.value)
  );
  const canReturnToGroup = computed(
    () => Boolean(order.value?.purchase_group_id) && auth.hasPermission('procurement.view_purchaseorder')
  );

  function backToList() {
    router.push(
      canReturnToGroup.value && order.value?.purchase_group_id
        ? { name: 'purchase-group-detail', params: { id: order.value.purchase_group_id } }
        : { name: 'purchase-orders', query: { view: 'orders' } }
    );
  }

  function updateOrder(result: VersionedPurchaseOrder) {
    order.value = toEditableOrder(result.data);
    etag.value = result.etag;
  }

  async function loadOrder() {
    orderRequestId += 1;
    const currentRequestId = orderRequestId;
    loading.value = true;
    loadError.value = '';
    setPricing.resetSet();
    order.value = null;
    etag.value = '';
    try {
      const result = await fetchVersionedPurchaseOrder(String(route.params.id || ''));
      if (currentRequestId !== orderRequestId) return;
      updateOrder(result);
    } catch (error) {
      if (currentRequestId !== orderRequestId) return;
      loadError.value = orderErrorMessage(error, '采购订单加载失败，请稍后重试。');
    } finally {
      if (currentRequestId === orderRequestId) loading.value = false;
    }
  }

  async function loadOptions() {
    optionsRequestId += 1;
    const currentRequestId = optionsRequestId;
    optionsLoading.value = true;
    optionsReady.value = false;
    optionsError.value = '';
    try {
      const result = await fetchPurchaseOrderSupplierOptions();
      if (currentRequestId !== optionsRequestId) return;
      options.value = result;
      optionsReady.value = true;
    } catch (error) {
      if (currentRequestId !== optionsRequestId) return;
      optionsError.value = orderErrorMessage(error, '供应商选项加载失败，请重试。');
    } finally {
      if (currentRequestId === optionsRequestId) optionsLoading.value = false;
    }
  }

  const load = () => Promise.all([loadOrder(), loadOptions()]);

  async function saveChanges(showSuccess = true): Promise<boolean> {
    if (!order.value || saving.value || !ready.value) return false;
    const skippedCount = order.value.lines.length - linesToBuy.value.length;
    if (skippedCount && !linesToBuy.value.length) {
      ElMessage.error(nothingToBuyMessage);
      return false;
    }
    const invalidPipe = linesToBuy.value.find(line => isMeterPipeLine(line) && pipeMeterError(line));
    if (invalidPipe) {
      ElMessage.error(`第 ${invalidPipe.line_number} 行：${pipeMeterError(invalidPipe)}`);
      return false;
    }
    saving.value = true;
    try {
      updateOrder(await updatePurchaseOrder(order.value.id, updatePayload(order.value), etag.value));
      markSaved();
      if (showSuccess) {
        ElMessage.success(
          skippedCount ? `采购订单已保存，${skippedCount} 项不买的材料已移出本单。` : '采购订单已保存。'
        );
      }
      return true;
    } catch (error) {
      ElMessage.error(orderErrorMessage(error, '采购订单保存失败。'));
      return false;
    } finally {
      saving.value = false;
    }
  }

  /** 返回 false 表示用户取消 */
  async function askToConfirm(draft: PurchaseOrderDetail, skippedCount = 0): Promise<boolean> {
    const skippedMessage = skippedCount ? `本批将跳过 ${skippedCount} 项材料。` : '';
    try {
      await ElMessageBox.confirm(
        `${skippedMessage}确认采购订单 ${draft.order_number} 后，将按默认模板生成供应商采购表草稿并直接打开。采购表发布仍需单独确认。`,
        '确认采购订单',
        { type: 'warning', confirmButtonText: '确认', cancelButtonText: '取消' }
      );
      return true;
    } catch {
      return false;
    }
  }

  async function submitDraft(draft: PurchaseOrderDetail): Promise<boolean> {
    try {
      updateOrder(await confirmVersionedPurchaseOrder(draft.id));
      markSaved();
      ElMessage.success('采购订单已确认。');
      return true;
    } catch (error) {
      ElMessage.error(orderErrorMessage(error, '采购订单确认失败。'));
      return false;
    }
  }

  async function confirmAndContinue() {
    if (!order.value || confirming.value || !canConfirm.value) return;
    const problems = confirmationErrors(order.value);
    if (problems.length) {
      await showProblems(problems);
      return;
    }
    confirming.value = true;
    try {
      // 保存会把不买的材料移出本单，所以有跳过时先问再保存
      const skippedCount = order.value.lines.length - linesToBuy.value.length;
      if (skippedCount && !(await askToConfirm(order.value, skippedCount))) return;
      if (!(await saveChanges(false)) || !order.value) return;
      if (order.value.status === 'DRAFT') {
        if (!skippedCount && !(await askToConfirm(order.value))) return;
        if (!(await submitDraft(order.value))) return;
      }
    } finally {
      confirming.value = false;
    }
    router.push({ name: 'supplier-purchase-sheets', query: { purchase_order_id: order.value.id } });
  }

  watch(() => route.params.id, load, { immediate: true });
  onBeforeUnmount(() => {
    orderRequestId += 1;
    optionsRequestId += 1;
  });

  return {
    canEdit,
    loading,
    saving,
    confirming,
    loadError,
    order,
    etag,
    options,
    optionsLoading,
    optionsReady,
    optionsError,
    supplierCount,
    totalScaled,
    totalAmount,
    canSave,
    canConfirm,
    canReturnToGroup,
    backToList,
    loadOrder,
    loadOptions,
    load,
    saveChanges,
    confirmAndContinue,
    ...setPricing
  };
}
