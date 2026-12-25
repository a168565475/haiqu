import { ref } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { placeTaskOrder } from '@/api/taskOrders';
import { createClientUuid } from '@/utils/clientUuid';
import type { TaskOrderPlaceInput } from '@/types/taskOrder';
import { formatScaled } from '../purchaseAmounts';
import { apiErrorMessage, responseStatus } from '../order-form/order-form-error';
import { lineInput } from './task-lines';
import type { TaskOrder } from './use-task-order';

export interface PlaceReview {
  suppliers: Array<{ id: string; name: string; count: number; amount: string }>;
  lineCount: number;
  total: string;
  /** 没填全、留在待下单的行 */
  rest: string[];
  input: TaskOrderPlaceInput;
  error: string;
  /** 没收到结果，可能已经下成功：只能原样再试，不能改 */
  uncertain: boolean;
}

/** 下单：先按供应商列出来核对，确认后一次完成确认采购和发布采购表 */
export function usePlaceOrder(order: TaskOrder, onPlaced: () => void) {
  const router = useRouter();
  const review = ref<PlaceReview | null>(null);

  function openReview() {
    order.actionError.value = order.firstFormatError();
    if (order.actionError.value) return;
    const lines = order.ready.value;
    if (!lines.length) {
      order.actionError.value = '还没有填全的行。每一行要有供应商、数量、单价、交期，四样都有才能下单。';
      return;
    }
    const suppliers = new Map<string, { count: number; total: bigint }>();
    for (const line of lines) {
      const group = suppliers.get(line.supplier_id!) ?? { count: 0, total: 0n };
      group.count += 1;
      group.total += order.amountOf(line);
      suppliers.set(line.supplier_id!, group);
    }
    review.value = {
      suppliers: Array.from(suppliers, ([id, group]) => ({
        id,
        name: order.supplierName(id) ?? '未命名供应商',
        count: group.count,
        amount: formatScaled(group.total)
      })),
      lineCount: lines.length,
      total: order.readyTotal.value,
      rest: order.taskLines.value.filter(line => !lines.includes(line)).map(line => line.part_name || '未命名物料'),
      input: {
        request_id: createClientUuid(),
        currency_id: order.form.currencyId,
        lines: order.taskLines.value.map(lineInput),
        line_ids: lines.map(line => line.purchase_group_line_id!),
        publish: true
      },
      error: '',
      uncertain: false
    };
  }

  function closeReview() {
    if (!order.busy.value && !review.value?.uncertain) review.value = null;
  }

  /** publish 为否就是“先看采购表再下单”：生成草稿，到采购表页面改好再发布 */
  async function place(publish: boolean) {
    const current = review.value;
    if (!current || order.busy.value) return;
    if (!current.uncertain) current.input.publish = publish;
    order.busy.value = true;
    current.error = '';
    try {
      const result = await placeTaskOrder(order.taskId, current.input, order.etag.value);
      const published = current.input.publish;
      review.value = null;
      order.apply(result, false);
      const placed = result.data.suppliers.filter(row => row.purchase_order_id === result.data.placed_order_id);
      if (published) {
        const left = order.taskLines.value.length;
        ElMessage.success(
          `已下单给 ${placed.length} 家供应商。${left ? `还有 ${left} 行留在待下单。` : '这张任务单都下完了。'}`
        );
        onPlaced();
      } else if (placed.length === 1 && placed[0].sheet_id) {
        router.push({ name: 'supplier-purchase-sheet-editor', params: { id: placed[0].sheet_id } });
      } else {
        router.push({ name: 'supplier-purchase-sheets', query: { purchase_order_id: result.data.placed_order_id } });
      }
    } catch (error) {
      const status = responseStatus(error);
      if (status === 409 || status === 412) {
        review.value = null;
        order.busy.value = false;
        await order.recover(error, '下单失败，请重试。');
      } else if (status) {
        current.uncertain = false;
        current.error = apiErrorMessage(error, '下单失败，请重试。');
      } else {
        current.uncertain = true;
        current.error = '没收到结果，可能已经下成功。请点“再试一次”，不会重复下单。';
      }
    } finally {
      order.busy.value = false;
    }
  }

  return { review, openReview, closeReview, place };
}
