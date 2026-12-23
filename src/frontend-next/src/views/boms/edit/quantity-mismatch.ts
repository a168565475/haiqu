import type { BomDetail } from '@/types/bom';
import { decimalDifferenceText, decimalValuesEqual, number } from '../bomEditorHelpers';

/** 与本 BOM 保存数量不一致的来源，逐项说明相差多少 */
export function quantityMismatchMessage(bom: BomDetail | null) {
  if (!bom) return '数量存在差异，请填写确认原因。';
  const baseline = bom.order_quantity;
  const details = [
    { label: '当前订单最新产品数量', value: bom.current_order_quantity },
    { label: 'Excel 原表数量', value: bom.source_quantity },
    { label: '生产批次合计数量', value: bom.batch_quantity }
  ].flatMap(({ label, value }) =>
    value === null || value === undefined || decimalValuesEqual(value, baseline)
      ? []
      : [`${label}为 ${number(value)}，与本 BOM 保存的订单数量相差 ${decimalDifferenceText(value, baseline)}`]
  );
  if (!details.length) return '数量存在差异，请填写确认原因。';
  return `本 BOM 保存的订单数量为 ${number(baseline)}；${details.join('；')}。请填写确认原因。`;
}
