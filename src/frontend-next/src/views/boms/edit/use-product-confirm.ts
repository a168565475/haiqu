import { computed, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { confirmBomProduct } from '@/api/boms';
import type { InquiryItem } from '@/types/inquiry';
import { apiError, isTemporaryBomRequestError } from './bom-request';
import { productItem } from './product-item';
import type { BomDocument } from './use-bom-document';
import type { ReferenceOptions } from './use-reference-options';

/** 核对本条产品信息。单独保存，不影响正在填写的用料 */
export function useProductConfirm(
  { bom, etag, canEdit, selectEditorTab }: BomDocument,
  { ensureEditorReferenceOptions }: ReferenceOptions
) {
  const productConfirmVisible = ref(false);
  const productConfirmLoading = ref(false);
  const productConfirmError = ref('');
  const productInfoVisible = ref(false);
  const productConfirmItem = computed(() => productItem(bom.value));

  function openProductConfirmDialog() {
    if (!bom.value) return;
    if (!canEdit.value) {
      productInfoVisible.value = true;
      return;
    }
    productConfirmError.value = '';
    productConfirmVisible.value = true;
    if (bom.value.product_master_id && !bom.value.product_catalog_id) ensureEditorReferenceOptions();
  }

  async function confirmProductInformation({ item }: { item: InquiryItem }) {
    if (
      !bom.value ||
      !(item.product_selection?.draft || item.product_catalog_id || item.product_id) ||
      productConfirmLoading.value
    )
      return;
    productConfirmLoading.value = true;
    productConfirmError.value = '';
    try {
      const result = await confirmBomProduct(
        bom.value.id,
        {
          ...(item.product_catalog_id || item.product_selection?.draft
            ? { product_catalog_id: item.product_catalog_id || null, product_selection: item.product_selection || null }
            : {
                product_id: item.product_id!,
                ...(item.product_color_id ? { product_color_id: item.product_color_id } : {})
              }),
          color_code:
            item.product_color_id && item.product_color_id !== bom.value.product_color_id
              ? ''
              : bom.value.product_color_code_snapshot || '',
          material: item.material
        },
        etag.value
      );
      if (!result.data.product_information_confirmed) throw new Error('服务器尚未确认产品信息，请重试。');
      // 产品核对独立保存：不调用 applyVersioned，避免服务器旧物料覆盖尚未保存的编辑内容。
      bom.value = result.data;
      etag.value = result.etag;
      productConfirmVisible.value = false;
      selectEditorTab('materials');
      ElMessage.success(
        result.data.status === 'VERIFIED'
          ? '当前 BOM 产品信息已更新，未重复回写上游。'
          : '产品信息已核对；确认 BOM 时再按首次规则回写上游。'
      );
    } catch (error) {
      productConfirmError.value = isTemporaryBomRequestError(error)
        ? '尚未收到产品核对结果。当前填写已保留，请先在 BOM 列表查看本单的产品核对状态。'
        : apiError(error, '产品信息确认失败，当前填写内容已保留，请检查后重试。');
    } finally {
      productConfirmLoading.value = false;
    }
  }

  return {
    productConfirmVisible,
    productConfirmLoading,
    productConfirmError,
    productInfoVisible,
    productConfirmItem,
    openProductConfirmDialog,
    confirmProductInformation
  };
}

export type ProductConfirm = ReturnType<typeof useProductConfirm>;
