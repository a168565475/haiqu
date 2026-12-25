import { computed } from 'vue';
import { ElMessage } from 'element-plus';
import { confirmVersionedPurchaseOrder, createPurchaseOrder } from '@/api/purchaseOrders';
import { useAuthStore } from '@/stores/auth';
import { formatScaled } from '../purchaseAmounts';
import { apiErrorMessage } from './order-form-error';
import type { FinalReview } from './types';
import type { FormState } from './use-form-state';
import type { LinePayload } from './use-line-payload';
import type { LineQuantity } from './use-line-quantity';
import type { LineValidation } from './use-line-validation';

interface Dependencies {
  quantity: LineQuantity;
  validation: LineValidation;
  payload: LinePayload;
  markSaved: () => void;
}

/** 保存草稿，或弹窗核对后直接确认采购 */
export function useFinalConfirm(state: FormState, { quantity, validation, payload, markSaved }: Dependencies) {
  const auth = useAuthStore();
  const { router, lines, options, finalReview, canReadSupplierSheets, sourceLoading, saving } = state;
  const canConfirmOrder = computed(
    () => auth.user?.is_superuser || auth.hasPermission('procurement.submit_purchaseorder')
  );

  /** 按供应商合计，顺序和供应商列表一致 */
  function supplierTotals(): FinalReview['suppliers'] {
    return options.value.suppliers.flatMap(supplier => {
      const rows = lines.value.filter(line => line.supplier_id === supplier.id);
      if (!rows.length) return [];
      const amount = rows.reduce((total, line) => total + (quantity.pricedAmount(line) ?? 0n), 0n);
      return [{ id: supplier.id, name: supplier.supplier_name, count: rows.length, amount: formatScaled(amount) }];
    });
  }

  async function createOrder(confirming: boolean): Promise<void> {
    if (saving.value) return;
    const message = confirming ? validation.validateConfirmation() : validation.validateDraft();
    if (message) {
      ElMessage.warning(message);
      return;
    }
    saving.value = true;
    try {
      const { data } = await createPurchaseOrder(payload.buildPayload());
      markSaved();
      ElMessage.success(confirming ? '打样采购已保存，请核对后确认。' : '草稿已保存。');
      await router.push(
        confirming
          ? { name: 'purchase-order-confirm', params: { id: data.id } }
          : { name: 'purchase-orders', query: { view: 'orders' } }
      );
    } catch (error) {
      ElMessage.error(apiErrorMessage(error, '保存失败，请稍后重试。'));
    } finally {
      saving.value = false;
    }
  }

  function confirmPurchase(): void {
    if (sourceLoading.value || saving.value) return;
    if (!canConfirmOrder.value) {
      // 没有确认权限的人只能存单，由确认页说明后续
      createOrder(true);
      return;
    }
    const error = validation.validateConfirmation();
    if (error) ElMessage.warning(error);
    else finalReview.value = { suppliers: supplierTotals(), error: '' };
  }

  function closeFinalReview(): void {
    if (!saving.value) finalReview.value = null;
  }

  /** 建单成功但确认失败时，单据已经在了，转到它的确认页继续，避免重复建单 */
  async function submitFinalReview(): Promise<void> {
    const review = finalReview.value;
    if (!review || saving.value) return;
    saving.value = true;
    try {
      const { data } = await createPurchaseOrder(payload.buildPayload());
      markSaved();
      let sheets = canReadSupplierSheets.value;
      try {
        await confirmVersionedPurchaseOrder(data.id);
        ElMessage.success('打样采购已确认。');
      } catch (error) {
        sheets = false;
        ElMessage.error(`采购单已保存，但确认没有成功：${apiErrorMessage(error, '请在本页核对后重新确认。')}`);
      }
      finalReview.value = null;
      await router.push(
        sheets
          ? { name: 'supplier-purchase-sheets', query: { purchase_order_id: data.id } }
          : { name: 'purchase-order-confirm', params: { id: data.id } }
      );
    } catch (error) {
      review.error = apiErrorMessage(error, '保存失败，请核对后重试。');
    } finally {
      saving.value = false;
    }
  }

  return { confirmPurchase, closeFinalReview, submitFinalReview, saveDraft: () => createOrder(false) };
}
