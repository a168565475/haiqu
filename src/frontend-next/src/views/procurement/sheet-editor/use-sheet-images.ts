import { computed } from 'vue';
import type { Ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import {
  deleteSupplierPurchaseSheetLineImage,
  deleteSupplierPurchaseSheetSealImage,
  supplierPurchaseSheetLineImageUrl,
  supplierPurchaseSheetSealImageUrl,
  uploadSupplierPurchaseSheetLineImage,
  uploadSupplierPurchaseSheetSealImage
} from '@/api/purchaseOrders';
import { useProtectedResourceUrls } from '@/composables/useProtectedResourceUrl';
import type { SupplierPurchaseSheet, VersionedSupplierPurchaseSheet } from '@/types/purchaseOrder';
import { sheetErrorMessage } from './sheet-text';

interface ImageContext {
  sheet: Ref<SupplierPurchaseSheet | null>;
  etag: Ref<string>;
  editable: Ref<boolean>;
  refreshPreview: () => Promise<void>;
}

function validateImage(file: File): boolean {
  if (!['image/jpeg', 'image/png', 'image/gif', 'image/webp'].includes(file.type)) {
    ElMessage.warning('采购表图片仅支持 JPG、PNG、GIF 或 WebP。');
    return false;
  }
  if (file.size <= 0 || file.size > 5 * 1024 * 1024) {
    ElMessage.warning('采购表图片必须大于 0 字节且不超过 5MB。');
    return false;
  }
  return true;
}

/** 甲方盖章和产品图片。整张采购表只放一张产品图，优先用已经有图的明细 */
export function useSheetImages({ sheet, etag, editable, refreshPreview }: ImageContext) {
  const imageLineIds = computed(
    () => new Set((sheet.value?.line_images || []).map(item => item.source_purchase_order_line_id))
  );
  const representativeImageLine = computed(() => {
    const lines = sheet.value?.content_snapshot.lines || [];
    return lines.find(line => imageLineIds.value.has(line.source_purchase_order_line_id)) || lines[0] || null;
  });
  const hasRepresentativeImage = computed(() =>
    Boolean(
      representativeImageLine.value &&
      imageLineIds.value.has(representativeImageLine.value.source_purchase_order_line_id)
    )
  );

  const sealSource = computed(() =>
    sheet.value?.seal_image ? supplierPurchaseSheetSealImageUrl(sheet.value.id, sheet.value.updated_at) : ''
  );
  const lineSource = computed(() =>
    sheet.value && representativeImageLine.value && hasRepresentativeImage.value
      ? supplierPurchaseSheetLineImageUrl(
          sheet.value.id,
          representativeImageLine.value.source_purchase_order_line_id,
          sheet.value.updated_at
        )
      : ''
  );
  const resources = useProtectedResourceUrls(() => [sealSource.value, lineSource.value]);
  const sealImage = computed(() => (resources.active.value ? resources.urlFor(sealSource.value) : ''));
  const lineImage = computed(() => (resources.active.value ? resources.urlFor(lineSource.value) : ''));

  async function apply(request: Promise<VersionedSupplierPurchaseSheet>, success: string, failure: string) {
    try {
      const result = await request;
      sheet.value = result.data;
      etag.value = result.etag;
      await refreshPreview();
      ElMessage.success(success);
    } catch (error) {
      ElMessage.error(sheetErrorMessage(error, failure));
    }
  }

  async function confirmRemoval(message: string, title: string) {
    try {
      await ElMessageBox.confirm(message, title, {
        type: 'warning',
        confirmButtonText: '移除',
        cancelButtonText: '取消'
      });
      return true;
    } catch {
      return false;
    }
  }

  async function uploadLineImage(file: File) {
    const line = representativeImageLine.value;
    if (!line || !sheet.value || !editable.value || !validateImage(file)) return;
    await apply(
      uploadSupplierPurchaseSheetLineImage(sheet.value.id, line.source_purchase_order_line_id, file, etag.value),
      '采购表图片已上传并登记。',
      '采购表图片上传失败。'
    );
  }

  async function removeLineImage() {
    const line = representativeImageLine.value;
    if (!line || !sheet.value || !editable.value) return;
    if (!(await confirmRemoval('确认移除这条采购明细的图片吗？', '移除图片')) || !sheet.value) return;
    await apply(
      deleteSupplierPurchaseSheetLineImage(sheet.value.id, line.source_purchase_order_line_id, etag.value),
      '采购表图片已移除。',
      '采购表图片移除失败。'
    );
  }

  async function uploadSealImage(file: File) {
    if (!sheet.value || !editable.value || !validateImage(file)) return;
    await apply(
      uploadSupplierPurchaseSheetSealImage(sheet.value.id, file, etag.value),
      '甲方盖章图片已上传并登记。',
      '盖章图片上传失败。'
    );
  }

  async function removeSealImage() {
    if (!sheet.value?.seal_image || !editable.value) return;
    if (!(await confirmRemoval('确认移除当前版本的甲方盖章图片吗？', '移除盖章图片')) || !sheet.value) return;
    await apply(
      deleteSupplierPurchaseSheetSealImage(sheet.value.id, etag.value),
      '甲方盖章图片已移除。',
      '盖章图片移除失败。'
    );
  }

  return {
    representativeImageLine,
    hasRepresentativeImage,
    sealImage,
    lineImage,
    uploadLineImage,
    removeLineImage,
    uploadSealImage,
    removeSealImage
  };
}
