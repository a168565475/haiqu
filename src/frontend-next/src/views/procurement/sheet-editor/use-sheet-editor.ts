import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import {
  createSupplierPurchaseSheetVersion,
  downloadSupplierPurchaseSheetXlsx,
  fetchSupplierPurchaseSheet,
  fetchSupplierPurchaseSheetPreview,
  publishSupplierPurchaseSheet
} from '@/api/purchaseOrders';
import { purchaseSheetPageStatus } from '@/composables/purchaseSheetPageStatus';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { downloadErrorMessage } from '@/utils/api-error';
import { downloadBlob } from '@/utils/download';
import { useAuthStore } from '@/stores/auth';
import type { PurchaseSheetPreview, SupplierPurchaseSheet } from '@/types/purchaseOrder';
import { hasAutoSeal, sheetErrorMessage } from './sheet-text';
import { useSheetDisplay } from './use-sheet-display';
import { useSheetImages } from './use-sheet-images';

export function useSheetEditor() {
  const auth = useAuthStore();
  const route = useRoute();
  const router = useRouter();

  const sheet = ref<SupplierPurchaseSheet | null>(null);
  const etag = ref('');
  const loading = ref(false);
  const loadError = ref('');
  const publishing = ref(false);
  const publishVisible = ref(false);
  const publishError = ref('');
  const publishBlocked = ref(false);
  const originalPreview = ref<PurchaseSheetPreview | null>(null);
  const previewLoading = ref(false);
  const previewError = ref('');
  let previewRequest = 0;

  const activeAction = ref(false);
  const busy = computed(() => activeAction.value || publishing.value || loading.value);

  const packaging = computed(() => sheet.value?.purchase_scope === 'PACKAGING');
  const canManagePackaging = computed(
    () => auth.user?.is_superuser || auth.hasPermission('procurement.manage_packagingpurchase')
  );
  const canEdit = computed(() =>
    packaging.value
      ? canManagePackaging.value
      : auth.user?.is_superuser ||
        auth.moduleCan('procurement.change_supplierpurchasesheet', 'procurement.add_purchaseorder')
  );
  const canNewVersion = computed(() =>
    packaging.value
      ? canManagePackaging.value
      : auth.moduleCan('procurement.add_supplierpurchasesheet', 'procurement.add_purchaseorder')
  );
  const canPublish = computed(() =>
    packaging.value
      ? canManagePackaging.value
      : auth.user?.is_superuser ||
        auth.moduleCan('procurement.publish_supplierpurchasesheet', 'procurement.submit_purchaseorder')
  );
  const isPublished = computed(() => sheet.value?.status === 'PUBLISHED');
  const editable = computed(() => sheet.value?.status === 'DRAFT' && Boolean(canEdit.value));
  const autoSeal = computed(() => Boolean(sheet.value && hasAutoSeal(sheet.value)));

  /** 返回列表时保留来源：包材按本批或采购需求筛选，其他按采购订单 */
  const sheetsQuery = computed(() => {
    const orderQuery = { purchase_order_id: sheet.value?.purchase_order_id || undefined };
    if (!packaging.value) return orderQuery;
    const fromBatch = route.query.batch_session_id || route.query.purchase_group_id;
    return { ...route.query, purchase_scope: 'PACKAGING', ...(fromBatch ? {} : orderQuery) };
  });

  async function refreshOriginalPreview() {
    if (!sheet.value) return;
    previewRequest += 1;
    const request = previewRequest;
    previewLoading.value = true;
    previewError.value = '';
    try {
      const result = await fetchSupplierPurchaseSheetPreview(sheet.value.id);
      if (request !== previewRequest) return;
      originalPreview.value = result;
    } catch (error) {
      if (request === previewRequest) previewError.value = sheetErrorMessage(error, '采购表预览加载失败，请重试。');
    } finally {
      if (request === previewRequest) previewLoading.value = false;
    }
  }

  const display = useSheetDisplay({
    sheet,
    etag,
    editable,
    busy,
    reload: load,
    refreshPreview: refreshOriginalPreview
  });
  useUnsavedChanges(() => Boolean(display.pendingDisplayChanges.value));
  const images = useSheetImages({ sheet, etag, editable, refreshPreview: refreshOriginalPreview });

  async function load() {
    previewRequest += 1;
    originalPreview.value = null;
    previewError.value = '';
    display.resetDisplayChanges();
    loading.value = true;
    loadError.value = '';
    sheet.value = null;
    etag.value = '';
    try {
      const result = await fetchSupplierPurchaseSheet(String(route.params.id || ''));
      sheet.value = result.data;
      etag.value = result.etag;
      await refreshOriginalPreview();
    } catch (error) {
      loadError.value = sheetErrorMessage(error, '采购表加载失败。');
    } finally {
      loading.value = false;
    }
  }

  /** 保存、附件和发布一次只做一件，避免同一版本并发写入 */
  async function runAction(action: () => unknown) {
    if (busy.value || publishVisible.value || !sheet.value || loadError.value) return;
    activeAction.value = true;
    try {
      await action();
    } finally {
      activeAction.value = false;
    }
  }

  function publish() {
    if (sheet.value?.status !== 'DRAFT' || !canPublish.value || display.pendingDisplayChanges.value) return;
    publishError.value = '';
    publishBlocked.value = false;
    publishVisible.value = true;
  }

  async function confirmPublish() {
    if (!publishVisible.value || publishing.value || publishBlocked.value) return;
    if (!canPublish.value || sheet.value?.status !== 'DRAFT') return;
    publishing.value = true;
    publishError.value = '';
    try {
      const result = await publishSupplierPurchaseSheet(sheet.value.id, etag.value);
      sheet.value = result.data;
      etag.value = result.etag;
      publishVisible.value = false;
      ElMessage.success('采购表已发布，当前版本已锁定为只读。');
      await refreshOriginalPreview();
    } catch (error) {
      publishError.value = sheetErrorMessage(error, '采购表发布失败，请重试。');
      // 版本过期或没有权限时，再点一次也不会成功
      publishBlocked.value = isAxiosError(error) && [403, 412].includes(error.response?.status ?? 0);
    } finally {
      publishing.value = false;
    }
  }

  async function downloadXlsx() {
    if (!sheet.value || display.pendingDisplayChanges.value) return;
    const { id, sheet_number: number, version_number: version } = sheet.value;
    try {
      downloadBlob(await downloadSupplierPurchaseSheetXlsx(id), `${number}_V${version}.xlsx`);
    } catch (error) {
      ElMessage.error(await downloadErrorMessage(error, { fallback: 'Excel 下载失败。' }));
    }
  }

  async function newVersion() {
    if (sheet.value?.status !== 'PUBLISHED' || !canNewVersion.value) return;
    try {
      const result = await createSupplierPurchaseSheetVersion(sheet.value.id, etag.value);
      ElMessage.success(`已创建 V${result.data.version_number} 草稿。`);
      await router.replace({ name: 'supplier-purchase-sheet-editor', params: { id: result.data.id } });
      await nextTick();
      await load();
    } catch (error) {
      ElMessage.error(sheetErrorMessage(error, '新版本创建失败。'));
    }
  }

  const back = () => router.push({ name: 'supplier-purchase-sheets', query: sheetsQuery.value });

  watch(sheet, value => {
    purchaseSheetPageStatus.value = value ? { id: value.id, status: value.status } : null;
  });
  onMounted(load);
  onBeforeUnmount(() => {
    previewRequest += 1;
    purchaseSheetPageStatus.value = null;
  });

  return {
    sheet,
    loading,
    loadError,
    busy,
    packaging,
    canNewVersion,
    canPublish,
    isPublished,
    editable,
    autoSeal,
    publishing,
    publishVisible,
    publishError,
    publishBlocked,
    originalPreview,
    previewLoading,
    previewError,
    refreshOriginalPreview,
    load,
    runAction,
    publish,
    confirmPublish,
    downloadXlsx,
    newVersion,
    back,
    ...display,
    ...images
  };
}
