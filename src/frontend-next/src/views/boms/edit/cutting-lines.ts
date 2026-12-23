import { cuttingCalculation, cuttingCompatibilityValues } from '@/utils/bomCuttingQuantities';
import type { BomLineInput } from '@/types/bom';

export function isPipeCuttingLine(line: BomLineInput | null | undefined) {
  if (!line) return false;
  return `${line.category || ''} ${line.cutting_category || ''}`.includes('管材');
}

/** 按裁剪口径回写兼容字段；档案行保留所选单位 */
export function syncCuttingValues(line: BomLineInput, orderQuantity: string | undefined) {
  const selectedUnit = line.material_catalog_id ? line.unit : undefined;
  const values = cuttingCompatibilityValues(line, orderQuantity);
  if (values) Object.assign(line, values);
  else if (cuttingCalculation(line, orderQuantity).mode === 'legacy') {
    line.cutting_pieces_per_set = null;
    line.cutting_sets_per_product = null;
  }
  if (selectedUnit) line.unit = selectedUnit;
}

export function normalizeTubeCutPieceCount(line: BomLineInput) {
  line.tube_cut_piece_count = String(line.tube_cut_piece_count || '').trim();
}
