import { ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { batchPublishSupplierPurchaseSheets } from '@/api/purchaseOrders';
import { errorResponse } from '../list-error';
import { sheetErrorMessage } from './sheet-display';

interface SheetPublishOptions {
  packaging: Ref<boolean>;
  loadError: Ref<string>;
  load: () => Promise<void>;
}

/** 批量发布：先弹窗确认张数，再提交；包材采购表状态变化时刷新列表让用户重新勾选 */
export function useSheetPublish({ packaging, loadError, load }: SheetPublishOptions) {
  const publishing = ref(false);
  const publishConfirmVisible = ref(false);
  const pendingPublishIds = ref<string[]>([]);
  const publishError = ref('');

  function openPublishConfirm(ids: string[]): void {
    pendingPublishIds.value = ids;
    publishError.value = '';
    publishConfirmVisible.value = true;
  }

  function closePublishConfirm(): void {
    if (publishing.value) return;
    publishConfirmVisible.value = false;
    pendingPublishIds.value = [];
    publishError.value = '';
  }

  async function confirmBatchPublish(): Promise<void> {
    if (publishing.value || !pendingPublishIds.value.length) return;
    publishing.value = true;
    publishError.value = '';
    try {
      const published = await batchPublishSupplierPurchaseSheets([...pendingPublishIds.value]);
      ElMessage.success(`已发布 ${published.length} 张供应商采购表。`);
      publishConfirmVisible.value = false;
      pendingPublishIds.value = [];
      await load();
    } catch (error) {
      publishError.value = sheetErrorMessage(error, '批量发布失败，请检查采购表内容后重试。');
      if (packaging.value && errorResponse(error)?.data?.error?.field_errors?.ids?.length) {
        publishConfirmVisible.value = false;
        pendingPublishIds.value = [];
        await load();
        ElMessage.warning({
          message: loadError.value ? publishError.value : `${publishError.value}列表已刷新，请重新勾选草稿采购表。`,
          showClose: true,
          duration: 6000
        });
      }
    } finally {
      publishing.value = false;
    }
  }

  return {
    publishing,
    publishConfirmVisible,
    pendingPublishIds,
    publishError,
    openPublishConfirm,
    closePublishConfirm,
    confirmBatchPublish
  };
}
