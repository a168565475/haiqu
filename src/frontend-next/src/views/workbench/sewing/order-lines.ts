import type { SewingQuantityLine, SewingWorkbenchOrder } from '@/types/sewingOutsourcingWorkbench';

const DAY = 86_400_000;

export interface OrderLineRow {
  key: string;
  order: SewingWorkbenchOrder;
  line: SewingQuantityLine | null;
  /** 发料看计划发料日，回货看部位自己的回货日，没有就用整单的 */
  due: string;
  daysLate: number;
  /** 同一张总单占几行；不是第一行的为 0 */
  span: number;
}

/** 一张总单拆成多行：发料类清单列投入材料，回货类清单列应回部位 */
export function orderLineRows(orders: SewingWorkbenchOrder[], sending: boolean, asOf: string): OrderLineRow[] {
  return orders.flatMap(order => {
    const lines = sending ? order.materials : order.parts;
    const rows = lines.length ? lines : [null];
    return rows.map((line, index) => {
      const due = sending ? order.planned_dispatch_date : line?.expected_return_date || order.expected_return_date;
      return {
        key: `${order.id}/${index}`,
        order,
        line,
        due,
        daysLate: (Date.parse(asOf) - Date.parse(due)) / DAY,
        span: index === 0 ? rows.length : 0
      };
    });
  });
}
