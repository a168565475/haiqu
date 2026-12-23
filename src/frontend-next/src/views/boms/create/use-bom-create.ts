import { computed, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import { createBom } from '@/api/boms';
import { apiErrorMessage } from '@/utils/api-error';
import { formatQuantity } from '@/utils/format';
import type { BomProductionTaskProduct, BomWebCreationMethod } from '@/types/bom';
import { batchDifferenceMessage } from './quantity-check';
import { unitName } from './task-products';
import { useHistorySearch } from './use-history-search';
import { useTaskSearch } from './use-task-search';

function errorText(error: unknown) {
  if (isAxiosError(error) && error.code === 'ECONNABORTED') return '请求超时，请稍后重试。';
  return apiErrorMessage(error, { fallback: '操作失败，请检查填写内容。' });
}

/** 新建 BOM：在任务表里选产品，弹窗里选空白新建或复制历史 BOM 后创建 */
export function useBomCreate() {
  const route = useRoute();
  const router = useRouter();

  const submitting = ref(false);
  const requestedMethod = String(route.query.method || '').toUpperCase();
  const creationMethod = ref<BomWebCreationMethod>(requestedMethod === 'COPY' ? 'COPY' : 'BLANK');
  const quantityDifferenceReason = ref('');

  const tasks = useTaskSearch(errorText);
  const selectedProduct = ref<BomProductionTaskProduct | null>(null);
  const dialogVisible = ref(false);
  const history = useHistorySearch(tasks.options, errorText);
  const { selectedHistory } = history;

  /** 有内容时必须填写数量差异说明 */
  const quantityDifference = computed(() =>
    batchDifferenceMessage(selectedProduct.value, unitName(selectedProduct.value))
  );
  const canSubmit = computed(
    () =>
      Boolean(selectedProduct.value) &&
      (creationMethod.value !== 'COPY' || Boolean(selectedHistory.value)) &&
      !submitting.value &&
      (!quantityDifference.value || Boolean(quantityDifferenceReason.value.trim()))
  );

  /** 选中历史 BOM 后说明会带来什么、按哪个数量建立 */
  const copySummary = computed(() => {
    const source = selectedHistory.value?.bom;
    const product = selectedProduct.value;
    if (!source || !product) return '';
    const unit = unitName(product);
    const sourceQuantity = formatQuantity(source.order_quantity, source.product_unit_name || unit);
    return (
      `将复制 ${source.section_count} 个用料分类、${source.line_count} 行明细。` +
      `历史 BOM 为 ${sourceQuantity}，本次按 ${formatQuantity(product.order_quantity, unit)}创建草稿。`
    );
  });

  function selectProduct(item: BomProductionTaskProduct) {
    selectedProduct.value = item;
    selectedHistory.value = null;
    quantityDifferenceReason.value = '';
    history.searchHistory('');
    dialogVisible.value = true;
  }

  function closeDialog() {
    if (!submitting.value) dialogVisible.value = false;
  }

  /** 从生产任务单带着产品进来时直接选好 */
  async function load() {
    await tasks.loadOptions();
    const productId = String(route.query.production_task_product_id || '');
    const requested = tasks.options.value?.production_task_products.find(item => item.id === productId);
    if (requested) selectProduct(requested);
  }

  async function submit() {
    if (!canSubmit.value || !selectedProduct.value) {
      ElMessage.warning('请先完成必填信息和校验。');
      return;
    }
    const product = selectedProduct.value;
    submitting.value = true;
    try {
      const result = await createBom({
        productionTaskProductId: product.id,
        creationMethod: creationMethod.value,
        sourceBomId: creationMethod.value === 'COPY' ? selectedHistory.value?.bom.id : undefined,
        taskEtag: product.task_etag,
        quantityDifferenceReason: quantityDifferenceReason.value
      });
      ElMessage.success(`${result.bom_number} 创建成功。`);
      // 页签会保留本页：关掉弹窗，并把建过的产品移出任务表
      dialogVisible.value = false;
      product.existing_bom_count = 1;
      await router.push({ name: 'bom-edit', params: { bomId: result.id } });
    } catch (error) {
      ElMessage.error(errorText(error));
    } finally {
      submitting.value = false;
    }
  }

  watch(creationMethod, method => {
    if (method === 'COPY') return;
    selectedHistory.value = null;
    history.searchHistory('');
  });

  return {
    ...tasks,
    ...history,
    selectedProduct,
    dialogVisible,
    submitting,
    creationMethod,
    quantityDifferenceReason,
    quantityDifference,
    copySummary,
    canSubmit,
    load,
    selectProduct,
    closeDialog,
    submit
  };
}
