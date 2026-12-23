import { computed, ref } from 'vue';
import type { Ref } from 'vue';
import { useRoute } from 'vue-router';
import { ElMessage } from 'element-plus';
import { fetchProductionSalesOrderSource, fetchProductionSalesOrderSources } from '@/api/productionTasks';
import { createClientUuid } from '@/utils/clientUuid';
import { multiplyAmount4 } from '@/utils/salesCny';
import type {
  ProductionSalesOrderSource,
  ProductionSalesOrderSourceBatch,
  ProductionSalesOrderSourceSummary,
  ProductionTaskOptions
} from '@/types/productionTask';
import { taskWriteError } from '../task-write-error';
import { draftQuantity, formatQuantity, joinText, sumByUnit } from './create-model';
import type { ColorProductionLine, Plan, ProductSummary, Requirement } from './create-model';
import { linesProblem } from './create-validation';

const BATCH_UNAVAILABLE = '当前交付批次已取消或已分配完成，请返回销售订单核对。';

const hasAmount = (value: unknown) => value !== null && value !== undefined;

interface Context {
  options: Ref<ProductionTaskOptions | null>;
  plan: Plan;
  loading: Ref<boolean>;
  /** 换来源后回到第一步 */
  restart: () => void;
}

/** 从销售订单的交付批次带出产品 */
export function useSourceOrder({ options, plan, loading, restart }: Context) {
  const route = useRoute();
  const queryText = (value: unknown) => (typeof value === 'string' ? value : '');
  /** 从销售订单页带着订单进来时，只能用这张订单 */
  const hasSalesContext = computed(() => route.query.sales_order_id !== undefined);
  const sourceOrderId = computed(() => queryText(route.query.sales_order_id).trim());

  const sourceLoadError = ref('');
  const orderLoading = ref(false);
  const sourceSearchKeyword = ref('');
  const orderChoices = ref<ProductionSalesOrderSourceSummary[]>([]);
  const selectedOrderId = ref('');
  const selectedBatchId = ref('');
  const order = ref<ProductionSalesOrderSource | null>(null);
  const colorLines = ref<ColorProductionLine[]>([]);
  let latestOrderRequest = 0;

  const activeBatches = computed(() => order.value?.delivery_batches.filter(batch => batch.status === 'ACTIVE') || []);
  const selectedBatch = computed(() => activeBatches.value.find(batch => batch.id === selectedBatchId.value) || null);
  const sourceById = computed(() => new Map((selectedBatch.value?.lines || []).map(line => [line.id, line])));

  const sourceLine = (draft: ColorProductionLine) => sourceById.value.get(draft.sourceLineId);
  const salesOrderLine = (draft: ColorProductionLine) =>
    order.value?.lines?.find(line => line.id === sourceLine(draft)?.sales_order_line_id);

  function sourceColorText(draft: ColorProductionLine) {
    const line = salesOrderLine(draft);
    const catalogColor = options.value?.colors.find(color => color.id === line?.product_color_id);
    return line?.customer_color_snapshot?.trim() || catalogColor?.color_name || '—';
  }

  const sourceName = (draft: ColorProductionLine) =>
    salesOrderLine(draft)?.customer_product_name_snapshot || sourceLine(draft)?.product_name || '';
  function sourceDescription(draft: ColorProductionLine) {
    const line = salesOrderLine(draft);
    const specification =
      line?.specification_display || line?.customer_specification_snapshot || line?.specification_snapshot;
    return joinText(sourceColorText(draft), specification, line?.material_snapshot);
  }

  function unitName(draft: ColorProductionLine) {
    const line = salesOrderLine(draft);
    const code = sourceLine(draft)?.unit_code;
    const unit = options.value?.units.find(item => item.id === line?.unit_id || item.unit_code === code);
    return line?.unit_name || unit?.unit_name || '单位未维护';
  }

  const sourceAmount = (draft: ColorProductionLine) =>
    multiplyAmount4(draft.quantity, salesOrderLine(draft)?.unit_price_cny);
  const sourceSummaries = computed<ProductSummary[]>(() =>
    colorLines.value.map(line => ({
      key: line.key,
      name: sourceName(line),
      description: sourceDescription(line),
      quantity: `${formatQuantity(line.quantity)} ${unitName(line)}`,
      amount: sourceAmount(line),
      packaging: line.packagingMethod,
      production: line.specialRequirements
    }))
  );
  function setSourceRequirement(key: string, requirement: Requirement, value: string) {
    const line = colorLines.value.find(row => row.key === key);
    if (line) line[requirement === 'packaging' ? 'packagingMethod' : 'specialRequirements'] = value;
  }

  const productionSummary = computed(() =>
    sumByUnit(colorLines.value.map(line => ({ unit: unitName(line), amount: line.quantity })))
  );
  const remainingSummary = computed(() =>
    sumByUnit(
      colorLines.value.map(line => ({
        unit: unitName(line),
        amount: Number(sourceLine(line)?.remaining_quantity || 0)
      }))
    )
  );
  const sourceAmountsReady = computed(() =>
    Boolean(
      order.value &&
      hasAmount(order.value.total_amount_cny) &&
      colorLines.value.every(row => hasAmount(salesOrderLine(row)?.unit_price_cny))
    )
  );

  function clearOrder() {
    order.value = null;
    selectedBatchId.value = '';
    colorLines.value = [];
  }

  function resetLines(batch: ProductionSalesOrderSourceBatch | null) {
    colorLines.value = (batch?.lines || [])
      .map(line => {
        const orderLine = order.value?.lines?.find(item => item.id === line.sales_order_line_id);
        return {
          key: createClientUuid(),
          sourceLineId: line.id,
          productColorId: '',
          quantity: draftQuantity(line),
          specialRequirements: orderLine?.quality_requirements || '',
          packagingMethod: orderLine?.packaging_requirements || ''
        };
      })
      .filter(line => line.quantity > 0);
    plan.productionBatchNumber = batch?.batch_number || '';
    plan.plannedStartDate = '';
    plan.plannedEndDate = '';
  }

  /** 业务员、下单日期、交期、误差沿用销售订单 */
  function copyOrderToPlan() {
    if (!order.value) return;
    plan.salespersonId = order.value.salesperson?.id || '';
    plan.orderDate = order.value.order_date || '';
    plan.deliveryDate = selectedBatch.value?.planned_delivery_date || '';
    plan.tolerance = order.value.order_tolerance_percent || '0';
  }

  const hasCapacity = (batch?: ProductionSalesOrderSourceBatch | null) =>
    Boolean(batch?.lines.some(line => draftQuantity(line) > 0));

  function pickBatch(batches: ProductionSalesOrderSourceBatch[], preferredBatchId: string) {
    const active = batches.filter(batch => batch.status === 'ACTIVE');
    // 指定了批次就不能擅自换成别的批次
    if (preferredBatchId) return active.find(batch => batch.id === preferredBatchId) || null;
    return active.find(hasCapacity) || null;
  }

  async function loadOrder(orderId: string, preferredBatchId = '') {
    latestOrderRequest += 1;
    const requestId = latestOrderRequest;
    sourceLoadError.value = '';
    if (!orderId) {
      clearOrder();
      return;
    }
    loading.value = true;
    try {
      const { data } = await fetchProductionSalesOrderSource(orderId);
      if (requestId !== latestOrderRequest || selectedOrderId.value !== orderId) return;
      if (!['CONFIRMED', 'FULFILLING'].includes(data.status) || data.has_remaining_production_capacity === false) {
        clearOrder();
        sourceLoadError.value = '该销售订单尚未确认、已结束或已分配完成，不能创建生产任务单。';
        return;
      }
      order.value = data;
      const batch = pickBatch(data.delivery_batches, preferredBatchId);
      selectedBatchId.value = batch?.id || '';
      if (preferredBatchId && !hasCapacity(batch)) sourceLoadError.value = BATCH_UNAVAILABLE;
      resetLines(batch);
      copyOrderToPlan();
    } catch (error) {
      if (requestId !== latestOrderRequest) return;
      clearOrder();
      sourceLoadError.value = `无法读取来源销售订单：${taskWriteError(error)}`;
    } finally {
      if (requestId === latestOrderRequest) loading.value = false;
    }
  }

  async function loadOrders(keyword = '') {
    if (hasSalesContext.value) {
      orderChoices.value = [];
      selectedOrderId.value = sourceOrderId.value;
      if (!sourceOrderId.value) {
        sourceLoadError.value = '来源销售订单参数无效，请返回销售订单重新进入。';
        return;
      }
      await loadOrder(sourceOrderId.value, queryText(route.query.delivery_batch_id));
      if (order.value) orderChoices.value = [order.value];
      return;
    }
    orderLoading.value = true;
    try {
      const result = await fetchProductionSalesOrderSources(keyword.trim() || undefined);
      orderChoices.value = result.data.filter(item => item.has_remaining_production_capacity !== false);
    } finally {
      orderLoading.value = false;
    }
  }

  /** 只有一张可选时直接打开；有多张要用户自己选，免得没看清就用错订单 */
  async function openOnlyOrder() {
    if (orderChoices.value.length !== 1) return;
    selectedOrderId.value = orderChoices.value[0].id;
    await loadOrder(selectedOrderId.value);
  }

  async function searchSourceOrders() {
    try {
      await loadOrders(sourceSearchKeyword.value);
    } catch (error) {
      ElMessage.error(taskWriteError(error));
    }
  }

  async function selectSourceOrder(orderId: string) {
    if (hasSalesContext.value && sourceOrderId.value !== orderId) return;
    if (selectedOrderId.value === orderId && order.value) return;
    selectedOrderId.value = orderId;
    restart();
    await loadOrder(orderId);
  }

  function changeBatch() {
    restart();
    resetLines(selectedBatch.value);
    sourceLoadError.value = colorLines.value.length ? '' : BATCH_UNAVAILABLE;
    plan.deliveryDate = selectedBatch.value?.planned_delivery_date || '';
  }

  const sourceProductText = (item: ProductionSalesOrderSourceSummary) => item.product_names?.join('、') || '—';
  function sourceBatchText(item: ProductionSalesOrderSourceSummary) {
    if (order.value?.id === item.id && selectedBatch.value) return selectedBatch.value.batch_number;
    return `共 ${item.delivery_batch_count} 批`;
  }

  function sourceProblem() {
    if (sourceLoadError.value) return sourceLoadError.value;
    if (!order.value || !selectedBatch.value) return '请选择已确认的销售订单和有效交付批次。';
    if (!sourceAmountsReady.value) return '来源销售订单尚未保存人民币金额，请先完善销售订单。';
    return linesProblem(colorLines.value, sourceById.value);
  }

  return {
    hasSalesContext,
    sourceLoadError,
    orderLoading,
    sourceSearchKeyword,
    orderChoices,
    selectedOrderId,
    selectedBatchId,
    order,
    colorLines,
    activeBatches,
    selectedBatch,
    sourceLine,
    salesOrderLine,
    sourceName,
    sourceDescription,
    sourceAmount,
    sourceSummaries,
    setSourceRequirement,
    unitName,
    productionSummary,
    remainingSummary,
    sourceAmountsReady,
    clearOrder,
    copyOrderToPlan,
    loadOrder,
    loadOrders,
    openOnlyOrder,
    searchSourceOrders,
    selectSourceOrder,
    changeBatch,
    sourceProductText,
    sourceBatchText,
    sourceProblem
  };
}
