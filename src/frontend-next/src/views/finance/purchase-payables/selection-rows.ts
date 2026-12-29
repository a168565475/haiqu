import type {
  PayableQuantityReview,
  PayableSettlementChoice,
  PurchasePayableLine
} from '@/types/financePurchasePayables';
import { scaledProduct } from '@/views/procurement/purchaseAmounts';
import { displayCents } from '../statementAmounts';
import {
  formatAmount,
  formatUnitPrice,
  lineCurrency,
  quantityText,
  rowsForPayableLine,
  statusLabels
} from './payable-display';
import type { PayableTableRow } from './payable-display';

/** 同一套餐的零件排在一起，结算和价格合并成一格；非首行为 0 */
export type SelectionRow = PayableTableRow & { pricingRowSpan: number };
export type SelectionAmount = { cents: bigint; currency: string; reference: boolean };

const basisLabel = { MATCHED: '数量一致', ORDER: '按订单', ACCEPTED: '按合格实收', AGREED: '按双方约定' };
const mergedColumns = ['settlement_basis', 'reference_unit_price', 'amount', 'unit_price'];

/** 按供应商排好；勾选套餐里的一个零件就带出整套 */
export function groupSelection(rows: PayableTableRow[]): SelectionRow[] {
  const groups = new Map<string, PayableTableRow[]>();
  const sorted = [...rows].sort((first, second) => first.supplier_name.localeCompare(second.supplier_name, 'zh-CN'));
  for (const row of sorted) {
    const anchor = row.package_summary?.anchor_component_id;
    const key = anchor ? `${row.legacy_package ? 'legacy' : 'package'}:${anchor}` : row.id;
    if (!groups.has(key)) groups.set(key, anchor ? rowsForPayableLine(row, true) : [row]);
  }
  return [...groups.values()].flatMap(group =>
    group.map((row, index) => ({ ...row, pricingRowSpan: index === 0 ? group.length : 0 }))
  );
}

/** 旧套餐还能在这里核价：没计入期初、有订单套数，并且不是待核实 */
export function editableLegacyPackage(row: SelectionRow) {
  const summary = row.package_summary;
  if (!row.legacy_package || row.covered_by_opening || !summary?.order_quantity) return false;
  return Boolean(summary.legacy_pricing) && summary.legacy_pricing?.state !== 'NEEDS_REVIEW';
}

export function spanSelectionPricing({ row, column }: { row: SelectionRow; column: { property?: string } }) {
  if (!mergedColumns.includes(column.property ?? '')) return undefined;
  return row.pricingRowSpan ? [row.pricingRowSpan, 1] : [0, 0];
}

function basisText(row: PurchasePayableLine) {
  const review = row.quantity_review;
  if (!review) return '—';
  if (row.package?.state === 'NEEDS_REVIEW') return '待核实';
  if (row.package?.whole_order && !review.settlement_basis) {
    if (review.selection_required) return '待选择';
    return row.package.state === 'WAITING_QUALITY' ? '待质检' : '待到齐';
  }
  if (row.package?.whole_order) return row.package.full_order_received ? '按整单' : '按谈好的金额';
  if (review.settlement_basis) {
    return `${basisLabel[review.settlement_basis]} ${quantityText(review.selection_quantity, review.receipt_unit)}`;
  }
  if (!review.quantity_known) return '待核实';
  return review.selection_required ? '待选择' : '—';
}

export function selectionBasisText(row: SelectionRow, line: PurchasePayableLine) {
  if (!row.legacy_package) return basisText(line);
  const pricing = row.package_summary?.legacy_pricing;
  if (pricing?.state === 'READY') {
    return pricing.has_difference ? '待选择' : `按订单 ${quantityText(row.package_summary?.order_quantity, '套')}`;
  }
  if (pricing?.can_close_short) return '待选择';
  if (pricing?.state === 'WAITING_QUALITY') return '待质检';
  return pricing?.state === 'WAITING_COMPONENTS' ? '待齐套' : '待核实';
}

type QuantityOptions = Pick<PayableQuantityReview, 'order_limit' | 'accepted_option' | 'receipt_unit'>;
export type SettlementOptions = QuantityOptions & {
  canChooseOrder: boolean;
  canChooseAccepted: boolean;
  needsReference: boolean;
  /** 整单一口价没到齐就完成采购：只填谈好的金额，没有数量 */
  wholeOrder?: boolean;
};

function legacyOptions(row: SelectionRow): SettlementOptions | undefined {
  const pricing = row.package_summary?.legacy_pricing;
  if (!pricing || !(pricing.can_close_short || (pricing.state === 'READY' && pricing.has_difference))) return undefined;
  return {
    order_limit: row.package_summary?.order_quantity ?? null,
    accepted_option: null,
    receipt_unit: '套',
    canChooseOrder: pricing.state === 'READY',
    canChooseAccepted: false,
    needsReference: pricing.can_close_short
  };
}

/** 数量有差异时可选的结算依据；没有差异或数量未核实时不给选 */
export function settlementOptions(row: SelectionRow, line?: PurchasePayableLine): SettlementOptions | undefined {
  if (row.legacy_package) return legacyOptions(row);
  const review = line?.quantity_review;
  const bundle = line?.package;
  if (!review?.selection_required || !review.quantity_known) return undefined;
  if (bundle && !bundle.full_order_received && !bundle.can_close_short) return undefined;
  return {
    order_limit: review.order_limit,
    accepted_option: review.accepted_option,
    receipt_unit: review.receipt_unit,
    canChooseOrder: !bundle || bundle.full_order_received,
    canChooseAccepted: !bundle,
    needsReference: Boolean(bundle?.can_close_short),
    wholeOrder: bundle?.whole_order
  };
}

export function basisQuantity(options: QuantityOptions & { wholeOrder?: boolean }, basis: PayableSettlementChoice) {
  if (basis === 'ORDER') return options.order_limit;
  if (basis === 'ACCEPTED') return options.accepted_option;
  return options.wholeOrder ? '1' : '';
}

export const selectionReferenceUnitPrice = (row: SelectionRow, line: PurchasePayableLine) =>
  row.package_summary ? row.package_summary.reference_unit_price : line.reference_unit_price;

function packageUnit(row: SelectionRow) {
  if (!row.package_summary) return undefined;
  return row.package_summary.whole_order ? '整单' : '套';
}

export const selectionReferencePrice = (row: SelectionRow, line: PurchasePayableLine) =>
  formatUnitPrice(selectionReferenceUnitPrice(row, line), line, packageUnit(row));

/** 已核价的用应付金额；没核价的按结算数量乘单价给参考金额 */
export function selectionAmount(row: SelectionRow, line: PurchasePayableLine): SelectionAmount | null {
  const currency = lineCurrency(line) ?? '';
  if (!row.legacy_package && line.amount !== null) {
    const cents = scaledProduct(line.amount, '1', 2);
    return cents === null ? null : { cents, currency, reference: false };
  }
  const settled = !row.legacy_package && (!row.package_summary || line.package?.state === 'READY');
  const price = line.unit_price ?? selectionReferenceUnitPrice(row, line) ?? '';
  const cents = settled ? scaledProduct(line.settlement_quantity ?? '', price, 2) : null;
  const total = cents ?? scaledProduct(row.package_summary?.reference_amount ?? '', '1', 2);
  return total === null ? null : { cents: total, currency, reference: true };
}

export function selectionTotal(row: SelectionRow, line: PurchasePayableLine, amount: SelectionAmount | null) {
  if (amount) {
    return `${formatAmount(displayCents(amount.cents), amount.currency)}${amount.reference ? '（参考）' : ''}`;
  }
  if (row.legacy_package) return row.status_display === '待核实' ? '待核实' : statusLabels[row.status];
  const price = line.unit_price ?? selectionReferenceUnitPrice(row, line);
  return price === null || price === undefined ? '待核价' : '待定结算数量';
}

/** 按币种分别合计，金额未定的另外计数 */
export function supplierTotals(amounts: Array<SelectionAmount | null>) {
  const totals = new Map<string, SelectionAmount>();
  const known = amounts.filter(amount => amount !== null);
  for (const amount of known) {
    const prior = totals.get(amount.currency);
    totals.set(amount.currency, {
      currency: amount.currency,
      cents: amount.cents + (prior?.cents ?? 0n),
      reference: amount.reference || Boolean(prior?.reference)
    });
  }
  return { totals: [...totals.values()], pending: amounts.length - known.length };
}
