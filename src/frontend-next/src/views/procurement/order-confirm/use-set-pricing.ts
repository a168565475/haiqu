import { computed, ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchVersionedPurchaseGroup } from '@/api/purchaseGroups';
import type { PurchaseOrderDetail } from '@/types/purchaseOrder';
import { applySetPricing, orderSetQuantity } from '../purchaseSetPricing';
import type { SetPricingChange } from '../purchaseSetPricing';
import { orderErrorMessage } from './order-error';
import { purchaseQuantity } from './order-line';
import type { OrderLine } from './order-line';

/** 按套计价窗口。currentRequest 用来丢弃换单后才返回的旧结果 */
export function useSetPricing(order: Ref<PurchaseOrderDetail | null>, currentRequest: () => number) {
  const editingSetId = ref('');
  /** 新套餐默认的套数，取采购需求的产品订单数量；同一张单只读一次 */
  const defaultSetQuantity = ref<string | null>(null);

  const setCandidates = computed(() => {
    if (!editingSetId.value || !order.value) return [];
    return order.value.lines.map(line => {
      const quantityText = purchaseQuantity(line) || '';
      return { ...line, quantityText, eligible: Number(quantityText) > 0 };
    });
  });
  const setSource = computed(() =>
    setCandidates.value.find(line => line.purchase_group_line_id === editingSetId.value)
  );

  async function openSet(line: OrderLine) {
    const groupId = order.value?.purchase_group_id;
    if (!groupId || !line.purchase_group_line_id) return;
    if (!line.set_pricing && defaultSetQuantity.value === null) {
      const requestId = currentRequest();
      try {
        const { data } = await fetchVersionedPurchaseGroup(groupId);
        if (requestId !== currentRequest()) return;
        defaultSetQuantity.value = orderSetQuantity(data);
      } catch (error) {
        if (requestId !== currentRequest()) return;
        ElMessage.warning(orderErrorMessage(error, '订单数量读取失败，请手填采购套数。'));
      }
    }
    editingSetId.value = line.purchase_group_line_id;
  }

  function saveSet(change: SetPricingChange) {
    if (order.value) applySetPricing(order.value.lines, change);
    editingSetId.value = '';
  }

  function resetSet() {
    editingSetId.value = '';
    defaultSetQuantity.value = null;
  }

  return { editingSetId, defaultSetQuantity, setCandidates, setSource, openSet, saveSet, resetSet };
}
