import { ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { deletePurchaseOrder, fetchVersionedPurchaseOrder } from '@/api/purchaseOrders';
import type { PurchaseOrderListItem } from '@/types/purchaseOrder';
import { orderErrorMessage } from './order-error';

export function useOrderRemoval(reloadAll: () => Promise<unknown>) {
  const deletingId = ref('');

  async function removeOrder(row: PurchaseOrderListItem): Promise<void> {
    try {
      await ElMessageBox.confirm(
        row.purchase_group_id
          ? `确定删除采购批次 ${row.order_number} 吗？系统将校验关联采购表及下游记录；删除后可在原采购需求中追加新批次。`
          : `确定删除采购订单 ${row.order_number} 吗？已生成的供应商采购表、历史版本及归档文件也会一并删除。删除后无法恢复，但可以从原生产订单重新创建。`,
        '删除采购订单',
        {
          type: 'warning',
          confirmButtonText: '确认删除',
          cancelButtonText: '取消',
          confirmButtonClass: 'el-button--danger'
        }
      );
    } catch (error) {
      if (error !== 'cancel' && error !== 'close') {
        ElMessage.error(orderErrorMessage(error, '无法打开删除确认框。'));
      }
      return;
    }

    deletingId.value = row.id;
    try {
      // 属于采购需求的批次要带版本号删除，单独的采购订单不需要
      const snapshot = row.purchase_group_id ? await fetchVersionedPurchaseOrder(row.id) : null;
      if (snapshot && !snapshot.etag) throw new Error('采购单版本信息缺失，请刷新后重试。');
      await deletePurchaseOrder(row.id, snapshot?.etag);
      ElMessage.success('采购订单及关联供应商采购表已删除。');
      await reloadAll();
    } catch (error) {
      ElMessage.error(orderErrorMessage(error, '采购订单删除失败，请稍后重试。'));
    } finally {
      deletingId.value = '';
    }
  }

  return { deletingId, removeOrder };
}
