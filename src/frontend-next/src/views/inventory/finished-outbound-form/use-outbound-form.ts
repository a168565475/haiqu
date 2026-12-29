import { computed, reactive, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import { createFinishedGoodsOutbound, fetchInventoryOptions, fetchOutboundBatches } from '@/api/inventory';
import { onPageReturn } from '@/composables/usePageActive';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { apiErrorMessage } from '@/utils/api-error';
import { createClientUuid } from '@/utils/clientUuid';
import { formatQuantity } from '@/utils/format';
import type { FinishedGoodsReceipt, InventoryEmployeeOption } from '@/types/inventory';

export type OutboundRow = FinishedGoodsReceipt & { outbound_quantity: string; outbound_quantity_per_box: string };

const MAX_LINES = 100;
const MAX_IMAGES = 20;
const MAX_IMAGE_SIZE = 5 * 1024 * 1024;

const today = () => new Date().toLocaleDateString('sv-SE');
const emptyShipment = () => ({
  shipment_date: today(),
  loading_fee: 0 as number | null,
  other_fee: 0 as number | null,
  remark: ''
});
const errorText = (error: unknown) => apiErrorMessage(error, { fallback: '请求失败，请重试。' });
/** 没收到结果时不知道有没有出成；编号不变，再点一次最多只出一张单 */
const submitErrorText = (error: unknown) =>
  isAxiosError(error) && !error.response
    ? '没有收到出库结果，这张单可能已经出库。请不要刷新或改数量，直接再点一次“生成出货单”，不会重复扣库存。'
    : errorText(error);
const wholeNumber = (value: string) => /^\d+$/.test(value) && Number.isSafeInteger(Number(value));

export function quantityWarning(row: OutboundRow) {
  const raw = row.outbound_quantity.trim();
  if (!raw) return '';
  if (!wholeNumber(raw)) return '请填写整数数量。';
  return Number(raw) > row.remaining_quantity
    ? `最多可出库 ${formatQuantity(row.remaining_quantity, row.unit_name)}`
    : '';
}

/** 只核对本次要出库的行，没填数量的行不拦 */
export function boxWarning(row: OutboundRow) {
  if (!(Number(row.outbound_quantity) > 0)) return '';
  const value = row.outbound_quantity_per_box.trim();
  return wholeNumber(value) && Number(value) > 0 ? '' : '每箱数量须为正整数。';
}

const invalidImage = (file: File) =>
  !/\.(jpe?g|png|gif|webp)$/i.test(file.name) || file.size <= 0 || file.size > MAX_IMAGE_SIZE;

/** 从成品汇总带来的范围：按生产任务（可限仓库、库区），或直接指定入库批次 */
function useScope() {
  const { query } = useRoute();
  const text = (key: string) => String(query[key] || '');
  const receiptIds = text('receipt_ids')
    .split(',')
    .map(value => value.trim())
    .filter(Boolean);
  const taskId = text('production_task_id');
  const scope = taskId
    ? {
        production_task_id: taskId,
        warehouse_id: text('warehouse_id') || undefined,
        zone_id: text('zone_id') || undefined
      }
    : receiptIds;
  return { scope, empty: !taskId && !receiptIds.length };
}

export function useOutboundForm(focusFirst: () => void) {
  const router = useRouter();
  const { scope, empty } = useScope();
  const loading = ref(false);
  const submitting = ref(false);
  const submitted = ref(false);
  const errorMessage = ref('');
  const submitError = ref('');
  const rows = ref<OutboundRow[]>([]);
  const loadingImages = ref<File[]>([]);
  const employees = ref<InventoryEmployeeOption[]>([]);
  const form = reactive({ responsible_employee_id: '', ...emptyShipment() });

  let requestId = createClientUuid();

  const locked = computed(() => submitting.value || submitted.value);
  const selectedRows = computed(() => rows.value.filter(row => Number(row.outbound_quantity) > 0));
  const hasError = computed(() => rows.value.some(row => quantityWarning(row) || boxWarning(row)));

  const { markSaved } = useUnsavedChanges(
    () => ({
      form,
      images: loadingImages.value.map(file => [file.name, file.size]),
      lines: rows.value.map(row => [row.id, row.outbound_quantity, row.outbound_quantity_per_box])
    }),
    () => rows.value.length > 0
  );

  async function load() {
    if (empty) {
      errorMessage.value = '没有可出库的库存批次，请从库存汇总选择记录。';
      return;
    }
    loading.value = true;
    errorMessage.value = '';
    try {
      const [batches, options] = await Promise.all([fetchOutboundBatches(scope), fetchInventoryOptions()]);
      rows.value = batches.map(row => ({
        ...row,
        outbound_quantity: '',
        outbound_quantity_per_box: String(row.quantity_per_box || 1)
      }));
      employees.value = options.employees ?? [];
      submitted.value = false;
    } catch (error) {
      errorMessage.value = errorText(error);
    } finally {
      loading.value = false;
    }
    if (!errorMessage.value) focusFirst();
  }

  function submitProblem() {
    if (!form.responsible_employee_id) return '请选择出库负责人。';
    if (!form.shipment_date) return '请选择出货日期。';
    if (!selectedRows.value.length) return '请至少填写一条出库数量。';
    if (new Set(selectedRows.value.map(row => row.task_number_snapshot)).size !== 1) {
      return '一张出货单只能包含同一生产任务单或同一原单号的库存。';
    }
    if (selectedRows.value.length > MAX_LINES) {
      return `每张出货单最多填写 ${MAX_LINES} 个入库批次，请分单出库。`;
    }
    if (loadingImages.value.length > MAX_IMAGES || loadingImages.value.some(invalidImage)) {
      return `最多上传 ${MAX_IMAGES} 张 JPG、PNG、GIF 或 WebP 图片，单张不能超过 5MB。`;
    }
    return '';
  }

  const payload = () => ({
    client_request_id: requestId,
    responsible_employee_id: form.responsible_employee_id,
    shipment_date: form.shipment_date,
    loading_fee: form.loading_fee ?? 0,
    other_fee: form.other_fee ?? 0,
    remark: form.remark,
    items: selectedRows.value.map(row => ({
      receipt_id: row.id,
      expected_remaining_quantity: row.remaining_quantity,
      outbound_quantity: Number(row.outbound_quantity),
      quantity_per_box: Number(row.outbound_quantity_per_box)
    }))
  });

  async function submit() {
    if (loading.value || locked.value || hasError.value) return;
    const problem = submitProblem();
    if (problem) {
      ElMessage.warning(problem);
      return;
    }
    submitting.value = true;
    submitError.value = '';
    try {
      const result = await createFinishedGoodsOutbound(payload(), loadingImages.value);
      submitted.value = true;
      markSaved();
      ElMessage.success('出库单已生成。');
      await router.push({ name: 'finished-goods-outbound-detail', params: { outboundId: result.id } });
    } catch (error) {
      submitError.value = submitErrorText(error);
    } finally {
      submitting.value = false;
    }
  }

  // 已生成过出货单的页面再打开时，按最新库存重新开始一张
  onPageReturn(async () => {
    if (!submitted.value) return;
    rows.value = [];
    loadingImages.value = [];
    requestId = createClientUuid();
    Object.assign(form, emptyShipment());
    await load();
    markSaved();
  });

  return {
    loading,
    submitting,
    submitted,
    locked,
    errorMessage,
    submitError,
    rows,
    loadingImages,
    employees,
    form,
    selectedRows,
    hasError,
    load,
    submit
  };
}

export type OutboundFormState = ReturnType<typeof useOutboundForm>;
