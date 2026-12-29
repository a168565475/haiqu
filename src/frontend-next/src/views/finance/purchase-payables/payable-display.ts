import { materialAttributeFields } from '@/utils/materialAttributes';
import type { StatusTone } from '@/components/list/status-tone';
import type {
  PayableListPackageComponent,
  PurchasePayable,
  PurchasePayableLine,
  PurchasePayableListLine,
  PurchasePayableStatus
} from '@/types/financePurchasePayables';
import { purchaseMaterialName, purchaseMaterialSpecification } from '@/views/procurement/purchaseMaterialDisplay';

export const statusLabels: Record<PurchasePayableStatus, string> = {
  WAITING_PRICE: '待核对',
  WAITING_FINANCE_CONFIRM: '待财务确认',
  WAITING_PAYMENT: '待付款',
  PARTIALLY_PAID: '部分已付',
  PAID: '已结清',
  VOID: '已作废'
};
const statusTones: Record<PurchasePayableStatus, StatusTone> = {
  WAITING_PRICE: 'waiting',
  WAITING_FINANCE_CONFIRM: 'waiting',
  WAITING_PAYMENT: 'active',
  PARTIALLY_PAID: 'active',
  PAID: 'done',
  VOID: 'neutral'
};

export const lineMaterial = (line: PurchasePayableLine) =>
  line.part_name || line.part_name_snapshot || line.material || line.material_snapshot || '—';
const lineSpecification = (line: PurchasePayableLine) => line.specification || line.specification_snapshot || '—';
const lineUnit = (line: PurchasePayableLine) =>
  line.accepted_unit || line.source_unit_text_snapshot || line.price_unit_text || '—';
export const lineCurrency = (line: PurchasePayableLine) => line.currency_code || line.currency_code_snapshot;
export const priceUnit = (line: PurchasePayableLine) =>
  line.price_unit_text || line.price_unit || line.source_unit_text_snapshot || line.accepted_unit;

export const unitText = (value: string | null | undefined) =>
  ['KG', '千克', '公斤'].includes((value || '').toUpperCase()) ? 'KG' : value || '—';
/** 去掉小数末尾补位的零 */
export const numberText = (value: string | null | undefined) =>
  value === null || value === undefined ? '—' : value.replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, '');
export const quantityText = (value: string | null | undefined, unit: string | null | undefined) =>
  value === null || value === undefined ? '—' : `${numberText(value)} ${unitText(unit)}`;
/** 大于零的数量或单价，按文字判断 */
export const isPositive = (value: string | null | undefined) =>
  /^\d*\.?\d*$/.test(value ?? '') && /[1-9]/.test(value ?? '');

function currencyText(currency: string | null | undefined) {
  if (currency === 'CNY') return ' 元';
  return currency ? ` ${currency}` : '';
}

export function formatAmount(value: string | null | undefined, currency: string | null | undefined) {
  if (!value) return '待确认';
  // 至少两位小数，第三、第四位有数才显示
  return `${value.replace(/(\.\d{2}\d*?)0+$/, '$1')}${currencyText(currency)}`;
}

export function formatUnitPrice(value: string | null | undefined, line: PurchasePayableLine, unit = priceUnit(line)) {
  if (!value) return '待核价';
  return `${formatAmount(value, lineCurrency(line))}${unit ? `/${unitText(unit)}` : ''}`;
}

function formatPackageAmount(value: string | null, row: PurchasePayableListLine, perSet = false) {
  if (value === null) return '待核实';
  const [integer, fraction] = (perSet ? numberText(value) : value).split('.');
  const amount = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (fraction ? `.${fraction}` : '');
  return `${formatAmount(amount, lineCurrency(row))}${perSet ? '/套' : ''}`;
}

function componentMaterial(component: PayableListPackageComponent) {
  const { name, specification, color } = component;
  return component.purchase_material ?? { part_name: name, specification, color };
}

function rowDisplay(row: PurchasePayableListLine, component: PayableListPackageComponent | null) {
  const summary = row.package_summary;
  const material = component
    ? componentMaterial(component)
    : (row.purchase_material ?? {
        part_name: lineMaterial(row),
        specification: lineSpecification(row),
        material: row.material
      });
  return {
    displayName:
      !component && summary ? summary.name : purchaseMaterialName(material, component?.name || lineMaterial(row)),
    displaySpecification: purchaseMaterialSpecification(material),
    displayColor: (component ? component.color : row.color) || '—',
    specificationAttributes: materialAttributeFields(material)
  };
}

/** 套餐按零件拆成多行，只有计价零件那一行显示整套价格 */
export function rowsForPayableLine(row: PurchasePayableListLine, fullPackage = false) {
  const summary = row.package_summary;
  const members = fullPackage ? (summary?.full_components ?? summary?.components) : summary?.components;
  const components = members?.length ? members : [null];
  return components.map(component => ({
    ...row,
    ...rowDisplay(row, component),
    id: component ? `${row.line_id}:${component.id}` : row.line_id,
    component,
    showsPackagePrice: !component || component.id === summary?.anchor_component_id
  }));
}
export type PayableTableRow = ReturnType<typeof rowsForPayableLine>[number];

export function listReferencePrice(row: PayableTableRow) {
  const summary = row.package_summary;
  if (!summary) return formatAmount(row.reference_unit_price, lineCurrency(row));
  if (summary.reference_unit_price === null) return '待核实';
  if (!row.showsPackagePrice) return '已含套价';
  if (summary.whole_order) return `整单 ${formatPackageAmount(summary.reference_unit_price, row)}`;
  const price = formatPackageAmount(summary.reference_unit_price, row, true);
  return summary.order_quantity === null ? price : `${quantityText(summary.order_quantity, '套')} × ${price}`;
}

export function listPayableAmount(row: PayableTableRow) {
  if (!row.package_summary) return formatAmount(row.amount, lineCurrency(row));
  if (!row.showsPackagePrice) return '—';
  if (row.legacy_package || row.status === 'WAITING_PRICE') return '待核价';
  if (row.status === 'WAITING_FINANCE_CONFIRM') return '待确认';
  return formatPackageAmount(row.amount, row);
}

type QuantityField = 'order_quantity' | 'received_quantity' | 'return_quantity' | 'accepted_quantity';

export const listQuantityColumns: Array<{ label: string; field: QuantityField }> = [
  { label: '实收数量', field: 'received_quantity' },
  { label: '退货数量', field: 'return_quantity' },
  { label: '合格数量', field: 'accepted_quantity' }
];

function lineQuantity(row: PayableTableRow, field: Exclude<QuantityField, 'order_quantity'>) {
  const review = row.quantity_review;
  const unit = review ? review.receipt_unit : lineUnit(row);
  if (review) return quantityText(review[field], unit);
  if (field === 'received_quantity') return quantityText(row.received_quantity, unit);
  const weight = field === 'return_quantity' ? row.return_weight_kg : row.accepted_weight_kg;
  return quantityText(unitText(unit) === 'KG' ? (weight ?? row[field]) : row[field], unit);
}

export function listQuantityText(row: PayableTableRow, field: QuantityField) {
  if (row.component) return quantityText(row.component[field], row.component.unit);
  if (field !== 'order_quantity') return lineQuantity(row, field);
  if (row.package_summary) return quantityText(row.package_summary.order_quantity, '套');
  const review = row.quantity_review;
  return quantityText(review?.order_quantity, review ? review.receipt_unit : lineUnit(row));
}

export const inboundDates = (row: PayableTableRow) =>
  row.component
    ? [...new Set(row.component.batches.map(batch => batch.inbound_date))].join(' / ') || '—'
    : row.inbound_date;

/** 切账日及以前收的货已算进期初余额，不再走核价和确认 */
export function payableTag(row: PurchasePayableListLine, status = row.payment_status || row.status) {
  if (row.covered_by_opening) return { label: '计入期初', tone: 'neutral' as const };
  // 整单一口价的包材没到齐，还不能核价
  if (row.package_summary?.whole_order && row.status_display === '待到齐') {
    return { label: '待到齐', tone: 'waiting' as const };
  }
  return { label: statusLabels[status], tone: statusTones[status] };
}

export const supplierName = (payable: PurchasePayable) =>
  payable.supplier_name || payable.supplier_name_snapshot || '未指定供应商';
