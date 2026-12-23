import { computed, ref, shallowRef } from 'vue';
import { useRoute } from 'vue-router';
import {
  fetchDirectReceivingLines,
  fetchEligibleMaterialLinesWithVersion,
  fetchEligibleMaterialPurchaseOrders,
  fetchMaterialReceivingOptions
} from '@/api/inventory';
import type {
  DirectReceivingDetails,
  EligibleMaterialPurchaseOrder,
  MaterialReceivingOptions
} from '@/types/inventory';
import type { ReceivingLine, ReceivingMode } from './receiving-line';

export interface LoadedLines {
  data: ReceivingLine[];
  materialSectionDisplay?: string;
  etag: string;
}

const textOf = (value: unknown) => (typeof value === 'string' ? value : '');

/** 收货的来源：采购单，或直接按生产任务单和材料分区 */
export function useReceivingSource() {
  const route = useRoute();
  // 每个任务及分区都有独立页签。切至其他页签时，未完成的请求仍属于打开时的任务
  const isDirect = route.name === 'material-purchase-direct-inbound';
  const taskId = isDirect ? textOf(route.params.taskId) : '';
  const directSection = isDirect ? textOf(route.query.material_section) : '';

  const directDetails = shallowRef<DirectReceivingDetails>();
  const purchaseOrders = ref<EligibleMaterialPurchaseOrder[]>([]);
  const selectedPurchaseOrderId = ref('');
  const options = ref<MaterialReceivingOptions>({ warehouses: [], zones: [] });

  const materialSection = computed(() =>
    isDirect ? directSection : textOf(route.query?.material_section) || undefined
  );
  const selectedOrder = computed(() => purchaseOrders.value.find(item => item.id === selectedPurchaseOrderId.value));
  const isSample = computed(() => selectedOrder.value?.source_type === 'SAMPLE');
  const mode = computed<ReceivingMode>(() => {
    if (isDirect) return 'DIRECT';
    return isSample.value ? 'SAMPLE' : 'ORDER';
  });
  const sourceId = computed(() => (isDirect ? taskId : selectedPurchaseOrderId.value));

  /** 草稿只属于同一张采购单，或同一任务的同一分区 */
  const draftSource = computed((): Record<string, string> => {
    if (isDirect) return { taskId, materialSection: directSection };
    return { purchaseOrderId: selectedPurchaseOrderId.value };
  });
  const draftKey = computed(() => {
    if (isDirect) return `direct-material-receiving-draft:v1:${taskId}:${directSection}`;
    const section = materialSection.value ? `:${materialSection.value}` : '';
    return `material-receiving-draft:v2:${selectedPurchaseOrderId.value}${section}`;
  });

  /** 读不到来源时返回要显示的原因；assertCurrent 在读完后确认仍是同一个人、页面还开着 */
  async function loadDirect(assertCurrent: () => void): Promise<LoadedLines | string> {
    if (!taskId || !directSection) return '请选择生产任务单和材料分区。';
    const [optionData, response] = await Promise.all([
      fetchMaterialReceivingOptions(),
      fetchDirectReceivingLines(taskId, directSection)
    ]);
    assertCurrent();
    if (!response.etag) return '未能核对入库明细版本，请刷新重试。';
    options.value = optionData;
    directDetails.value = response.data;
    const { lines, material_section_display: materialSectionDisplay } = response.data;
    return { data: lines, materialSectionDisplay, etag: response.etag };
  }

  async function loadOrder(assertCurrent: () => void): Promise<LoadedLines | string> {
    const orderId = textOf(route.params.purchaseOrderId);
    if (!orderId) return '采购单编号缺失，请从采购入库列表重新进入。';
    selectedPurchaseOrderId.value = orderId;
    const section = materialSection.value;
    // 三项同时读取，全部就绪后再恢复草稿，避免有效库区被尚未到达的选项误清空
    const [optionData, orderData, lineData] = await Promise.all([
      fetchMaterialReceivingOptions(),
      fetchEligibleMaterialPurchaseOrders({ purchase_order_id: orderId }),
      section ? fetchEligibleMaterialLinesWithVersion(orderId, section) : fetchEligibleMaterialLinesWithVersion(orderId)
    ]);
    assertCurrent();
    options.value = optionData;
    purchaseOrders.value = orderData;
    return selectedOrder.value ? lineData : '该采购单当前没有可入库明细。';
  }

  return {
    isDirect,
    directDetails,
    selectedPurchaseOrderId,
    options,
    materialSection,
    selectedOrder,
    isSample,
    mode,
    sourceId,
    draftSource,
    draftKey,
    loadSource: isDirect ? loadDirect : loadOrder
  };
}
