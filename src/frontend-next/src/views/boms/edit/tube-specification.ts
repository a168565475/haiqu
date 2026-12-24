import type { BomLineInput } from '@/types/bom';

/** 截面带上厚度，例如 25*15*1.5；只有旧规格文字时照原样显示 */
export function tubeSpecification(line: BomLineInput) {
  if (line.tube_diameter && line.tube_thickness) return `${line.tube_diameter}*${line.tube_thickness}`;
  return line.specification || `${line.tube_diameter || '—'} × ${line.tube_thickness || '—'}`;
}
