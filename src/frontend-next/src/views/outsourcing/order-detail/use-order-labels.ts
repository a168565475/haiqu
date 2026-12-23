import { computed } from 'vue';
import type { Ref } from 'vue';
import { isCuttingSource, isDirectSource, tubeOrderStatusLabel, tubeSourceLabels } from '@/utils/tubeOutsourcing';
import type { StatusTone } from '@/components/list/status-tone';
import type { TubeOrderDetail } from '@/types/tubeOutsourcing';
import { lineColumns } from './line-columns';
import { dateText, numberText } from './order-text';

type Phase = 'waiting' | 'dispatched' | 'cancelled';

const phaseTexts: Record<Phase, { quantity: string; footer: string; stock: string }> = {
  waiting: { quantity: '待发', footer: '待发出', stock: '待扣' },
  dispatched: { quantity: '已发', footer: '已发出', stock: '已扣' },
  cancelled: { quantity: '原单', footer: '原单数量', stock: '原单折算' }
};

const statusTones: Record<string, StatusTone> = {
  PENDING_DISPATCH: 'waiting',
  PROCESSING: 'active',
  COMPLETED: 'done',
  CANCELLED: 'neutral'
};

const statusNotes: Record<string, string> = {
  PENDING_DISPATCH: '尚未发出',
  PROCESSING: '本批已发出 · 回货在委外总单中分次登记',
  COMPLETED: '本批回货已登记结束',
  CANCELLED: '原单保留 · 未办理实际发出'
};

function pageTitleOf(order: TubeOrderDetail | null, printTracking: boolean) {
  if (printTracking || order?.screen_print_pieces) return '裁片丝印外发单';
  if (order?.sewing_inputs) return '车缝外发单';
  return `${isCuttingSource(order?.source_kind) ? '裁片' : '管材'}${order?.is_plan ? '委外加工单' : '外发单'}`;
}

interface ViewOptions {
  printTracking: boolean;
  /** 仓库视角不看面积计价、单价和金额 */
  warehouse: boolean;
}

/** 由单据得出的各处文字、列和状态颜色 */
export function useOrderLabels(detail: Ref<TubeOrderDetail | null>, { printTracking, warehouse }: ViewOptions) {
  const source = computed(() => detail.value?.source_kind);
  const cutting = computed(() => isCuttingSource(source.value));
  const pageTitle = computed(() => pageTitleOf(detail.value, printTracking));
  const materialName = computed(() => (cutting.value ? '辅料' : '五金'));
  const quantityUnit = computed(() => (cutting.value ? '套' : '支'));
  const sourceLabel = computed(() => (source.value ? tubeSourceLabels[source.value] || '—' : '—'));

  const state = computed(() => detail.value?.status || '');
  const stateLabel = computed(() =>
    tubeOrderStatusLabel(state.value, detail.value?.is_plan, detail.value?.screen_print_pieces)
  );
  /** 合单里每个产品各有状态，页头不标一个总状态 */
  const status = computed(() =>
    state.value && !detail.value?.sewing_group_id
      ? { label: stateLabel.value, tone: statusTones[state.value] ?? 'waiting' }
      : undefined
  );
  const headerFacts = computed(() =>
    source.value && !detail.value?.sewing_group_id ? [{ label: '材料来源', value: sourceLabel.value }] : []
  );
  const hasDispatched = computed(() => ['PROCESSING', 'COMPLETED'].includes(state.value));
  const phaseText = computed(() => {
    if (hasDispatched.value) return phaseTexts.dispatched;
    return state.value === 'CANCELLED' ? phaseTexts.cancelled : phaseTexts.waiting;
  });
  const statusNote = computed(() => statusNotes[state.value] ?? '');
  const locationLabel = computed(() => {
    if (isDirectSource(source.value)) return `${cutting.value ? '车缝' : '金工'}车间 · 已报工未入库`;
    return [detail.value?.warehouse_name, detail.value?.zone_name].filter(Boolean).join(' / ') || '—';
  });

  const info = computed(() => {
    const order = detail.value;
    if (!order) return [];
    return [
      { label: '生产任务单', value: order.task_number },
      { label: '外发单号', value: order.order_number },
      { label: '订单号', value: order.task_order_number },
      { label: '排产单号', value: order.schedule_number },
      { label: '订单量', value: `${numberText(order.quantity)} ${order.unit || ''}` },
      { label: '计划发出日', value: order.planned_dispatch_date },
      { label: '预计回货日', value: order.expected_return_date },
      { label: '产品名称', value: order.product_name },
      { label: '品号', value: order.product_number },
      { label: '货号', value: order.item_number },
      cutting.value ? { label: '外发工艺', value: order.craft_name } : { label: '订单喷塑色', value: order.color },
      { label: '建单日期', value: dateText(order.created_at) },
      { label: '建单人', value: order.created_by_name }
    ];
  });

  const columns = computed(() =>
    lineColumns({
      cutting: cutting.value,
      priced: !warehouse,
      source: source.value,
      quantityLabel: `${phaseText.value.quantity}${quantityUnit.value}数`,
      quantityUnit: quantityUnit.value,
      stockLabel: phaseText.value.stock
    })
  );

  return {
    source,
    cutting,
    pageTitle,
    materialName,
    quantityUnit,
    sourceLabel,
    state,
    stateLabel,
    status,
    headerFacts,
    hasDispatched,
    phaseText,
    statusNote,
    locationLabel,
    info,
    columns
  };
}
