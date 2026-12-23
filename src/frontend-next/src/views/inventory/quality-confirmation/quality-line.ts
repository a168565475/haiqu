import { pipeMeters, pipeRootsFromMeters, weighedProductionPipe } from '@/utils/pipeQuantities';
import type { StatusTone } from '@/components/list/status-tone';
import type { MaterialInboundLine } from '@/types/inventory';
import { hardwareReferenceCount } from '@/views/procurement/purchaseWeight';

export interface QualityRow {
  line: MaterialInboundLine;
  /** 只控制批量设置，确认时仍提交整批 */
  included: boolean;
  returnQuantity: string;
  quantityInputUnit: string;
  qualityRemark: string;
}

const quantityPattern = /^\d{1,14}(?:\.\d{1,4})?$/;
const kilogramUnits = ['KG', '千克', '公斤'];
const wholeUnits = ['根', '支', '套'];
const MAX_REMARK = 3000;

/** 用整数表示万分之一，保持接口支持的 4 位小数精度 */
export function scaled(value: string): bigint | null {
  if (!quantityPattern.test(value)) return null;
  const [whole = '0', fraction = ''] = value.split('.');
  return BigInt(whole) * 10000n + BigInt(fraction.padEnd(4, '0'));
}

function formatScaled(value: bigint): string {
  const whole = (value / 10000n).toLocaleString('zh-CN');
  const fraction = (value % 10000n).toString().padStart(4, '0').replace(/0+$/, '');
  return whole + (fraction ? `.${fraction}` : '');
}

function formatQuantity(value: string): string {
  const number = scaled(value);
  return number === null ? '—' : formatScaled(number);
}

export function inspectByRoots(line: MaterialInboundLine): boolean {
  return line.calculation_snapshot?.receipt_quantity_mode === 'ROOTS' || weighedProductionPipe(line);
}

export function isWeightPipe(line: MaterialInboundLine): boolean {
  if (inspectByRoots(line) || line.measurement_kind !== 'PIPE') return false;
  const measuredInKg = String(line.source_unit_text_snapshot || '').toUpperCase() === 'KG';
  return measuredInKg || (line.received_weight_kg ?? line.bar_weight_kg ?? null) !== null;
}

/** 按米收的管材，退货要折成整根 */
const isMeterPipe = (line: MaterialInboundLine) => line.measurement_kind === 'PIPE' && !isWeightPipe(line);

const isHardware = (line: MaterialInboundLine) => line.measurement_kind === 'HARDWARE_WEIGHT';
export const inspectByWeight = (line: MaterialInboundLine) => isWeightPipe(line) || isHardware(line);

/** 五金按公斤收货、按件核算时才需要单件重量 */
function hardwarePieces(line: MaterialInboundLine): boolean {
  return isHardware(line) && !kilogramUnits.includes(String(line.quantity_unit || line.piece_unit || '').toUpperCase());
}

const hardwareUnitWeight = (line: MaterialInboundLine) => line.calculation_snapshot?.hardware_unit_weight_kg;
const barWeight = (line: MaterialInboundLine) => scaled(String(line.bar_weight_kg ?? ''));

function receivedPieces(line: MaterialInboundLine): bigint | null {
  const count = scaled(String(line.received_piece_count ?? line.received_quantity));
  return count !== null && count % 10000n === 0n ? count / 10000n : null;
}

/** 到货数量，单位和退货数量一致 */
export function receivedInput({ line }: QualityRow): string {
  if (inspectByRoots(line)) return String(line.received_bar_count ?? '');
  if (inspectByWeight(line)) return String(line.received_weight_kg ?? '');
  return line.received_quantity;
}

export function returnRoots(row: QualityRow, quantity = row.returnQuantity): string {
  if (inspectByRoots(row.line)) return /^\d{1,14}$/.test(quantity) ? quantity : '';
  return pipeRootsFromMeters(quantity, row.line.raw_bar_length_m);
}

function acceptedPieces(row: QualityRow): bigint | null {
  const received = scaled(receivedInput(row));
  const returned = scaled(row.returnQuantity);
  if (received === null || returned === null || returned > received) return null;
  if (returned === received) return 0n;
  if (returned === 0n) return receivedPieces(row.line);
  const remaining = received - returned;
  const weight = `${remaining / 10000n}.${(remaining % 10000n).toString().padStart(4, '0')}`;
  return hardwareReferenceCount(weight, hardwareUnitWeight(row.line));
}

function partialReturnLeavesLessThanOneBar(row: QualityRow): boolean {
  if (!isWeightPipe(row.line) || row.line.calculation_snapshot?.receipt_root_rounding !== 'FLOOR') return false;
  const received = scaled(receivedInput(row));
  const returned = scaled(row.returnQuantity);
  const weight = barWeight(row.line);
  if (received === null || returned === null || weight === null) return false;
  return returned > 0n && returned < received && received - returned < weight;
}

/** 件数必须和到货时按单件重量折算的一致，退货后不能比到货多 */
function validHardwarePieces(row: QualityRow): boolean {
  const count = acceptedPieces(row);
  const received = receivedPieces(row.line);
  if (count === null || received === null) return false;
  return hardwareReferenceCount(receivedInput(row), hardwareUnitWeight(row.line)) === received && count <= received;
}

function validWeightPipe(row: QualityRow): boolean {
  const weight = barWeight(row.line);
  const { received_bar_count: roots } = row.line;
  if (weight === null || weight <= 0n || !Number.isInteger(roots) || Number(roots) <= 0) return false;
  return !partialReturnLeavesLessThanOneBar(row);
}

function validMeasurement(row: QualityRow): boolean {
  if (isMeterPipe(row.line) && returnRoots(row) === '') return false;
  if (hardwarePieces(row.line) && !validHardwarePieces(row)) return false;
  return !isWeightPipe(row.line) || validWeightPipe(row);
}

export function validRow(row: QualityRow): boolean {
  const returned = scaled(row.returnQuantity);
  const received = scaled(receivedInput(row));
  if (returned === null || received === null || received <= 0n || returned > received) return false;
  if (row.qualityRemark.length > MAX_REMARK || !validMeasurement(row)) return false;
  const whole = Boolean(row.line.material_catalog_id) && wholeUnits.includes(row.line.source_unit_text_snapshot);
  return !whole || returned % 10000n === 0n;
}

export const hasReturn = (row: QualityRow) => validRow(row) && scaled(row.returnQuantity) !== 0n;

/** 批量退货数量对每个勾选行都合适才能应用 */
export function bulkFits(rows: QualityRow[], bulk: { returnQuantity: string; remark: string }): boolean {
  const quantity = scaled(bulk.returnQuantity);
  if (quantity === null || bulk.remark.length > MAX_REMARK) return false;
  return rows.every(row => {
    if (isMeterPipe(row.line) && returnRoots(row, bulk.returnQuantity) === '') return false;
    const received = scaled(receivedInput(row));
    return received !== null && quantity <= received;
  });
}

export function receivedQuantityText(line: MaterialInboundLine): string {
  if (inspectByRoots(line)) return `${formatQuantity(String(line.received_bar_count))} 根`;
  if (!inspectByWeight(line)) return `${formatQuantity(line.received_quantity)} ${line.source_unit_text_snapshot}`;
  const { received_weight_kg: weight } = line;
  return weight === null || weight === undefined ? '重量未记录' : `${formatQuantity(weight)} kg`;
}

export function acceptedQuantityText(row: QualityRow): string {
  if (!validRow(row)) return '—';
  const accepted = scaled(receivedInput(row))! - scaled(row.returnQuantity)!;
  return `${formatScaled(accepted)} ${row.quantityInputUnit || ''}`.trim();
}

export function quantityHint(row: QualityRow): string {
  const { line } = row;
  if (inspectByRoots(line)) return `请填写退货整根数，最多 ${line.received_bar_count} 根。`;
  if (partialReturnLeavesLessThanOneBar(row)) return '剩余合格重量不足一整根，请核对退货重量。';
  if (hardwarePieces(line) && hardwareReferenceCount('1', hardwareUnitWeight(line)) === null) {
    return '采购单件重量未记录或无效，无法折算';
  }
  if (isWeightPipe(line) && (barWeight(line) ?? 0n) <= 0n) return '采购单根重量未记录或无效，无法折算';
  if (isMeterPipe(line)) return `按原长${line.raw_bar_length_m}米的整数倍填写，不能超过到货数量。`;
  return '不能超过到货数量，最多4位小数。';
}

export function rowStatus(row: QualityRow): { label: string; tone: StatusTone } {
  if (!validRow(row)) return { label: '待完善', tone: 'waiting' };
  if (!hasReturn(row)) return { label: '合格', tone: 'done' };
  const all = scaled(row.returnQuantity) === scaled(receivedInput(row));
  return { label: all ? '全部退货' : '部分退货', tone: 'danger' };
}

export const materialTitle = (line: MaterialInboundLine) =>
  line.part_name_snapshot || line.material_snapshot || '未命名物料';

/** 提交的一行：到货数量给后端核对，退货按重量、根数或原单位三选一 */
export function qualityPayload(row: QualityRow) {
  const { line } = row;
  const common = {
    line_id: line.id,
    expected_received_quantity: receivedInput(row),
    quality_remark: row.qualityRemark
  };
  if (weighedProductionPipe(line)) {
    return { ...common, expected_received_quantity: line.received_weight_kg, return_bar_count: row.returnQuantity };
  }
  if (inspectByWeight(line)) return { ...common, return_weight_kg: row.returnQuantity };
  if (line.measurement_kind === 'PIPE') return { ...common, return_bar_count: returnRoots(row) };
  return { ...common, return_quantity: row.returnQuantity };
}

export function asRecord(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

function savedQuantityOf(saved: Record<string, unknown>): string | undefined {
  const value = saved.returnQuantity;
  return typeof value === 'string' || typeof value === 'number' ? String(value) : undefined;
}

function restoredRoots(line: MaterialInboundLine, quantity: string | undefined, unit: unknown): string {
  if (quantity === undefined || (unit !== '根' && !weighedProductionPipe(line)))
    return String(line.return_bar_count ?? 0);
  if (unit === '根') return quantity;
  // 旧草稿只记录退货公斤。部分退货的根数由质检员核对
  const weight = scaled(quantity);
  if (weight === 0n) return '0';
  return weight !== null && weight === scaled(line.received_weight_kg!) ? String(line.received_bar_count) : '';
}

function restoredQuantity(line: MaterialInboundLine, saved: Record<string, unknown>): string {
  const quantity = savedQuantityOf(saved);
  if (inspectByRoots(line)) return restoredRoots(line, quantity, saved.quantityInputUnit);
  if (quantity === undefined) {
    return inspectByWeight(line) ? String(line.return_weight_kg ?? 0) : line.return_quantity || '0.00';
  }
  // 早期草稿没有记单位，米制管材当时存的是根数
  const savedInRoots = isMeterPipe(line) && saved.quantityInputUnit === undefined;
  return savedInRoots ? pipeMeters(quantity, line.raw_bar_length_m) : quantity;
}

function quantityUnit(line: MaterialInboundLine): string {
  if (inspectByRoots(line)) return '根';
  return inspectByWeight(line) ? 'kg' : line.source_unit_text_snapshot;
}

/** 按最新批次重建一行，再带回草稿或刷新前填写的内容 */
export function restoreRow(line: MaterialInboundLine, saved: Record<string, unknown>): QualityRow {
  return {
    line,
    included: typeof saved.included === 'boolean' ? saved.included : true,
    quantityInputUnit: quantityUnit(line),
    returnQuantity: restoredQuantity(line, saved),
    qualityRemark: typeof saved.qualityRemark === 'string' ? saved.qualityRemark : line.quality_remark || ''
  };
}
