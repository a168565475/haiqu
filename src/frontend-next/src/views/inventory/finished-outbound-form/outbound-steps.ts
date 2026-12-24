import type { GuideStep } from '@/hooks/use-step-guide';
import type { GuideContext } from '@/components/guide/guide-context';
import { find, inputBox, selectBox } from '@/components/guide/guide-targets';
import { blockedStep, countedText, distinctNames, isCounted, quantitySteps } from '@/components/guide/quantity-steps';
import type { QuantityRow } from '@/components/guide/quantity-steps';
import { tableRows } from '@/components/guide/table-rows';
import { boxWarning, quantityWarning } from './use-outbound-form';
import type { OutboundFormState, OutboundRow } from './use-outbound-form';

export const outboundPhases = ['选任务单', '填出多少', '填出货信息', '核对提交'];
export const outboundArea = '.outbound-table';
const REST = 'rest';
const FEE = 'fee';

function quantityRows(rows: OutboundRow[], names: string[]): QuantityRow[] {
  return rows.map((row, index) => ({
    name: rows.length > 1 ? names[index]! : '',
    unit: row.unit_name,
    max: row.remaining_quantity,
    value: row.outbound_quantity,
    error: quantityWarning(row).replace(/。$/, '')
  }));
}

/** 每箱数量默认带出入库时填的，只有填得不对才说 */
function boxSteps(rows: OutboundRow[], names: string[]): GuideStep[] {
  return rows.flatMap<GuideStep>((row, index) => {
    if (!boxWarning(row)) return [];
    return {
      key: `box:${row.id}`,
      phase: 1,
      text: `「${names[index]}」一箱装多少${row.unit_name}？`,
      tip: '只能填整数。没装箱就填 1。',
      target: () =>
        tableRows(outboundArea)[index]?.querySelector('input[aria-label$="每箱数量"]')?.closest('.el-input'),
      done: false,
      hold: 'typing',
      autoFocus: true
    };
  });
}

/** 成品出库的每一步，全部由表单当前的内容推出 */
export function outboundSteps(form: OutboundFormState, guide: GuideContext): GuideStep[] {
  const { rows, employees, form: shipment, submitError } = form;
  if (!rows.value.length) return [blockedStep('这张单没有能出的货。', '库存可能刚被出掉。', guide.changeDoc)];
  const names = distinctNames(
    rows.value,
    row => row.actual_color || row.product_name_snapshot,
    row => row.location_number || row.receipt_number
  );
  const quantities = quantityRows(rows.value, names);
  const fee = Number(shipment.loading_fee ?? 0) + Number(shipment.other_fee ?? 0);
  return [
    ...quantitySteps({
      verb: '出库',
      phase: 1,
      area: outboundArea,
      rows: quantities,
      line: guide.line,
      restSkipped: guide.settled.has(REST),
      skipRest: () => guide.settle(REST)
    }),
    ...boxSteps(rows.value, names),
    {
      key: 'employee',
      phase: 2,
      text: '谁负责这次出货？选他的名字。',
      tip: employees.value.length ? undefined : '名单是空的：仓库部还没有员工，要先请管理员添加。',
      target: selectBox('出库负责人'),
      done: Boolean(shipment.responsible_employee_id)
    },
    {
      key: 'date',
      phase: 2,
      text: '选出货日期。',
      target: inputBox('出货日期'),
      done: Boolean(shipment.shipment_date)
    },
    {
      key: FEE,
      phase: 2,
      text: '这次有装卸费吗？有就填上。',
      tip: '没有就不用填。装卸的照片也可以在这里传。',
      target: () => document.querySelector('input[aria-label="装卸费用"]')?.closest('.el-input-number'),
      done: fee > 0 || guide.settled.has(FEE),
      hold: 'typing',
      action: fee > 0 ? undefined : { label: '没有，下一步', run: () => guide.settle(FEE) }
    },
    {
      key: 'submit',
      phase: 3,
      text: '核对一下，对了就点「生成出货单」。',
      list: quantities.filter(isCounted).map(row => countedText(row, '出库')),
      tip: submitError.value || `出货日期 ${shipment.shipment_date}。点了以后就扣库存。`,
      target: find('[data-testid="finished-outbound-form"] footer .el-button--primary'),
      done: false
    }
  ];
}
