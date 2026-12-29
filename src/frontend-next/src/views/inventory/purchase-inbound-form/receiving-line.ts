import { compactDecimal } from '@/utils/compactDecimal';
import { pipeRootError, pipeRootsFromMeters, pipeRootsFromWeight } from '@/utils/pipeQuantities';
import type { DirectReceivingLine, EligibleMaterialLine } from '@/types/inventory';
import { hardwareReferenceCount } from '@/views/procurement/purchaseWeight';

/** DIRECT 按任务直接入库；SAMPLE 打样单按剩余量一次全收；ORDER 生产采购单分批收货 */
export type ReceivingMode = 'DIRECT' | 'SAMPLE' | 'ORDER';

export type ReceivingLine = Omit<EligibleMaterialLine, 'remaining_quantity'> &
  Partial<DirectReceivingLine> & { remaining_quantity?: string };

export interface ReceivingRow {
  line: ReceivingLine;
  supplierId: string;
  included?: boolean;
  receivedQuantity: string;
  quantityInputUnit: string;
  warehouseId: string;
  zoneId: string;
  remark: string;
}

const quantityPattern = /^\d{1,14}(?:\.\d{1,4})?$/;
const kilogramUnits = ['KG', '千克', '公斤'];
/** 按件计数的单位只能收整数 */
const wholeUnits = ['根', '支', '套'];

export function isPipe(line: ReceivingLine): line is ReceivingLine & { raw_bar_length_m: string } {
  return Boolean(line.raw_bar_length_m);
}

export function isWeightPipe(line: ReceivingLine): boolean {
  if (!isPipe(line) || line.receipt_quantity_mode === 'ROOTS') return false;
  return line.weight_unit === true || String(line.unit || '').toUpperCase() === 'KG';
}

export function isHardware(line: ReceivingLine): boolean {
  return line.measurement_kind === 'HARDWARE_WEIGHT';
}

/** 五金按公斤收货、按件核算时才需要单件重量 */
function hardwarePieces(line: ReceivingLine): boolean {
  return isHardware(line) && !kilogramUnits.includes(String(line.quantity_unit || line.piece_unit || '').toUpperCase());
}

export const hasArrivalQuantity = (row: Pick<ReceivingRow, 'receivedQuantity'>) => row.receivedQuantity.trim() !== '';

const remainingAmount = (line: ReceivingLine) => line.remaining_weight_kg ?? line.remaining_quantity;

/** 提交时带给后端核对的剩余量：按重量收的用重量，其余用原单位 */
export const expectedRemaining = (line: ReceivingLine) =>
  isHardware(line) || isWeightPipe(line) ? remainingAmount(line) : line.remaining_quantity;

export function receivedRoots(row: ReceivingRow, mode: ReceivingMode): string {
  const { line, receivedQuantity } = row;
  if (line.receipt_quantity_mode === 'ROOTS') return receivedQuantity;
  if (!isWeightPipe(line)) return pipeRootsFromMeters(receivedQuantity, line.raw_bar_length_m);
  if (mode === 'SAMPLE') return pipeRootsFromWeight(receivedQuantity, line.raw_bar_weight_kg);
  return hardwareReferenceCount(receivedQuantity, line.raw_bar_weight_kg)?.toString() ?? '';
}

const referencePieces = (row: ReceivingRow) => hardwareReferenceCount(row.receivedQuantity, row.line.unit_weight_kg);

export function weightConversionError(row: ReceivingRow, mode: ReceivingMode): string {
  const { line, receivedQuantity } = row;
  if (isWeightPipe(line)) {
    if (hardwareReferenceCount('1', line.raw_bar_weight_kg) === null) return '采购单根重量未记录或无效，无法折算';
    if (quantityPattern.test(receivedQuantity) && receivedRoots(row, mode) === '0') {
      return '折合 0 根，本次入库至少需要 1 根';
    }
  }
  if (hardwarePieces(line) && hardwareReferenceCount('1', line.unit_weight_kg) === null) {
    return '采购单件重量未记录或无效，无法折算';
  }
  return '';
}

/** 正在填的重量折合多少根或多少件；还没填出有效数字时只报资料问题 */
export function weightConversion(row: ReceivingRow, mode: ReceivingMode): string {
  const { line, receivedQuantity } = row;
  const error = weightConversionError(row, mode);
  if (!quantityPattern.test(receivedQuantity)) return error;
  if (isWeightPipe(line)) {
    const roots = receivedRoots(row, mode);
    if (!roots) return error;
    return `每根 ${compactDecimal(line.raw_bar_weight_kg)} 公斤，${error || `折合 ${roots} 根`}`;
  }
  if (error || !hardwarePieces(line)) return error;
  const count = referencePieces(row);
  const unit = line.quantity_unit || line.piece_unit;
  if (count === null || !unit) return '';
  return `每${unit} ${compactDecimal(line.unit_weight_kg)} 公斤，折合 ${count} ${unit}`;
}

const positive = (value: string) => quantityPattern.test(value) && Number(value) > 0;

export function validQuantity(row: ReceivingRow, mode: ReceivingMode): boolean {
  const { line, receivedQuantity } = row;
  if (mode === 'DIRECT' && line.receipt_quantity_mode === 'ROOTS') return !pipeRootError(receivedQuantity);
  if (mode === 'SAMPLE' && Number(receivedQuantity) > Number(remainingAmount(line))) return false;
  if (isHardware(line)) {
    return (!hardwarePieces(line) || referencePieces(row) !== null) && positive(receivedQuantity);
  }
  if (line.material_catalog_id && wholeUnits.includes(line.unit) && pipeRootError(receivedQuantity)) return false;
  if (isWeightPipe(line)) return positive(receivedQuantity) && !pipeRootError(receivedRoots(row, mode));
  if (isPipe(line)) return !pipeRootError(receivedRoots(row, mode));
  return positive(receivedQuantity);
}

/** 生产采购单允许多收，但必须写明原因；直接入库没有采购量可比，不要求 */
export function requiresOverReceiptRemark(row: ReceivingRow, mode: ReceivingMode): boolean {
  if (mode !== 'ORDER' || !row.included) return false;
  return Number(row.receivedQuantity) > Number(remainingAmount(row.line));
}

export function missingOverReceiptRemark(row: ReceivingRow, mode: ReceivingMode): boolean {
  return requiresOverReceiptRemark(row, mode) && !row.remark.trim();
}

/** 提交的数量字段：按重量收交公斤，管材交根数和原长，其余交原单位数量 */
export function receivingAmount(row: ReceivingRow, mode: ReceivingMode) {
  const { line, receivedQuantity } = row;
  if (isHardware(line) || isWeightPipe(line)) return { received_weight_kg: receivedQuantity };
  if (isPipe(line) || line.receipt_quantity_mode === 'ROOTS') {
    return { received_bar_count: receivedRoots(row, mode), raw_bar_length_m: line.raw_bar_length_m ?? undefined };
  }
  return { received_quantity: receivedQuantity };
}

/** 数量框的悬停说明 */
export function quantityHint(row: ReceivingRow, mode: ReceivingMode): string {
  const { line } = row;
  if (line.receipt_quantity_mode === 'ROOTS') return '请填写实际到货的整根数。';
  const error = weightConversionError(row, mode);
  if (error) return error;
  if (isPipe(line) && !isWeightPipe(line)) return `请按原长 ${line.raw_bar_length_m} 米的整数倍填写实际到货数量。`;
  return '填写大于 0 的实际到货数量，最多 4 位小数。';
}
