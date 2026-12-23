import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { syncBomOrderQuantity } from '@/api/boms';
import type { BomDetail } from '@/types/bom';
import { number } from '../bomEditorHelpers';
import { apiError, fetchBomForEditWithRetry } from './bom-request';
import type { BomDocument } from './use-bom-document';
import type { ProductConfirm } from './use-product-confirm';

/** 同步前说明订单改了什么、会怎样影响本单 */
function syncPrompt(bom: BomDetail) {
  const changeSummary = bom.is_order_product_outdated
    ? `生产任务中的产品已由“${bom.product_name_snapshot}”变更，请同步后人工复核原材料明细。`
    : `生产任务订单数量已由 ${number(bom.order_quantity)} 变为 ${number(bom.current_order_quantity)}。`;
  const versionNotice =
    bom.status === 'VERIFIED'
      ? '该 BOM 已提交；同步订单信息时会保留当前版本，并生成一个待提交的新版本。'
      : '同步后会更新产品与数量快照，管材表中的数量计算会按最新订单数量重新计算。';
  return `${changeSummary}${versionNotice}`;
}

/** 读取整单、首次核对产品、订单信息变化后的同步 */
export function useBomLoading(
  { bom, etag, quantityReason, canEdit, syncingQuantity, applyVersioned }: BomDocument,
  { productConfirmVisible, productInfoVisible, openProductConfirmDialog }: ProductConfirm
) {
  const route = useRoute();
  const router = useRouter();
  const loading = ref(true);
  const errorMessage = ref('');
  const automaticallyPromptedBomId = ref('');
  let bomLoadGeneration = 0;
  let bomLoadController: AbortController | undefined;
  let disposed = false;

  async function loadBom() {
    if (disposed) return;
    bomLoadGeneration += 1;
    const generation = bomLoadGeneration;
    bomLoadController?.abort();
    const controller = new AbortController();
    bomLoadController = controller;
    syncingQuantity.value = false;
    productConfirmVisible.value = false;
    productInfoVisible.value = false;
    const bomId = String(route.params.bomId || '');
    const isCurrentLoad = () =>
      !disposed && generation === bomLoadGeneration && bomId === String(route.params.bomId || '');
    if (!bomId) {
      errorMessage.value = '缺少 BOM 编号。';
      loading.value = false;
      return;
    }
    loading.value = true;
    errorMessage.value = '';
    let shouldPromptQuantitySync = false;
    try {
      const result = await fetchBomForEditWithRetry(bomId, controller.signal);
      // 取消请求不保证响应尚未到达，仍需拦住旧加载结果及其确认弹窗。
      if (!result || !isCurrentLoad()) return;
      applyVersioned(result);
      shouldPromptQuantitySync = result.data.is_order_quantity_outdated || result.data.is_order_product_outdated;
    } catch (error) {
      if (isCurrentLoad()) errorMessage.value = apiError(error);
      return;
    } finally {
      if (isCurrentLoad()) loading.value = false;
    }
    if (!isCurrentLoad()) return;
    if (bom.value && !bom.value.product_information_confirmed) openProductConfirmDialog();
    if (shouldPromptQuantitySync) requestOrderQuantitySync(true);
  }

  async function requestOrderQuantitySync(automatic = false) {
    const currentBom = bom.value;
    if (
      !(currentBom?.is_order_quantity_outdated || currentBom?.is_order_product_outdated) ||
      !canEdit.value ||
      syncingQuantity.value
    )
      return;
    const generation = bomLoadGeneration;
    const currentEtag = etag.value;
    const isCurrentSync = () =>
      !disposed && generation === bomLoadGeneration && currentBom.id === String(route.params.bomId || '');
    if (!isCurrentSync()) return;
    if (automatic) {
      if (automaticallyPromptedBomId.value === currentBom.id) return;
      automaticallyPromptedBomId.value = currentBom.id;
    }
    try {
      await ElMessageBox.confirm(syncPrompt(currentBom), '订单信息不一致，是否同步？', {
        type: 'warning',
        confirmButtonText: '同步订单信息',
        cancelButtonText: '暂不同步',
        closeOnClickModal: false
      });
    } catch {
      return;
    }

    if (!isCurrentSync()) return;
    syncingQuantity.value = true;
    try {
      const result = await syncBomOrderQuantity(currentBom.id, currentEtag);
      if (!isCurrentSync()) return;
      const targetBomId = result.data.id;
      applyVersioned(result);
      quantityReason.value = '';
      ElMessage.success('订单信息已同步，BOM 用量已按最新数量重新计算。');
      if (targetBomId !== String(route.params.bomId || '')) {
        await router.replace({ name: 'bom-edit', params: { bomId: targetBomId } });
      }
    } catch (error) {
      if (isCurrentSync()) ElMessage.error(apiError(error));
    } finally {
      if (isCurrentSync()) syncingQuantity.value = false;
    }
  }

  watch(() => route.params.bomId, loadBom);
  onMounted(loadBom);
  onBeforeUnmount(() => {
    disposed = true;
    bomLoadGeneration += 1;
    bomLoadController?.abort();
  });

  return { loading, errorMessage, loadBom, requestOrderQuantitySync };
}
