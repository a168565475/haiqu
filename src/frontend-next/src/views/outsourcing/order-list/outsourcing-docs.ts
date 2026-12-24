import { fetchUnifiedOutsourcingOrders } from '@/api/unifiedOutsourcing';
import { DOC_LIMIT, joinNote, singleDoc } from '@/components/guide/doc-guide';
import type { DocGuide } from '@/components/guide/doc-guide';
import type { UnifiedOutsourcingOrder } from '@/types/unifiedOutsourcing';
import { outsourcingStatusTag } from '../outsourcing-labels';
import { factoryName, offersWarehouseAction, productName } from './order-display';
import type { WarehouseAction } from './order-display';

/** 平时不列的状态：做完的不用再发，没发过料的收不回来。打单号找时照样列出 */
const idleStatuses: Record<WarehouseAction, string[]> = {
  dispatch: ['COMPLETED'],
  return: ['PENDING_DISPATCH', 'COMPLETED']
};

async function loadOrders(action: WarehouseAction, search: string) {
  const { data } = await fetchUnifiedOutsourcingOrders({
    page: 1,
    page_size: DOC_LIMIT,
    search: search || undefined,
    warehouse_stage: 'all'
  });
  return data
    .filter(row => offersWarehouseAction(row, action))
    .filter(row => search || !idleStatuses[action].includes(row.status))
    .map(row =>
      singleDoc(
        {
          key: row.row_key,
          title: row.production_task_number || row.order_number,
          note: joinNote([
            row.craft.name,
            factoryName(row),
            productName(row),
            row.order_number,
            outsourcingStatusTag(row).label
          ])
        },
        row
      )
    );
}

/** 仓库的委外：发料给加工厂、收加工厂做好的货 */
export const outsourcingGuides: DocGuide<UnifiedOutsourcingOrder>[] = [
  {
    key: 'dispatch',
    title: '教我发给加工厂',
    question: '发哪张外发单的料？点一下就开始。',
    placeholder: '打任务单号或外发单号',
    empty: '现在没有要发给加工厂的料。',
    note: '这里列的是还没做完的外发单。没看到就打单号找。',
    load: search => loadOrders('dispatch', search)
  },
  {
    key: 'return',
    title: '教我收加工厂的货',
    question: '加工厂送回来的是哪张单？点一下就开始。',
    placeholder: '打任务单号或外发单号',
    empty: '现在没有加工厂要送回来的货。',
    note: '这里列的是发过料、还没收完的外发单。没看到就打单号找。',
    load: search => loadOrders('return', search)
  }
];
