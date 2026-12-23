import type { BomDetail, BomLine, BomSection, BomSectionInput } from '@/types/bom';

/** 旧 Excel 的裁片可能放在其他分区，按表头认出来 */
function hasImportedPiece(section: BomSection, line: BomLine) {
  if (line.component_kind) return false;
  return Object.entries(section.headers || {}).some(([key, header]) => {
    const label = header.replace(/\s/g, '');
    if (label === '裁片量') return Boolean(String(line.cut_piece_quantity || '').trim());
    return label === '裁片名称' && Boolean(String(line.raw_values?.[key] || '').trim());
  });
}

/** 部位与裁片待整理的提示；本地不推断旧裁片已被迁移，保存后以服务器结果为准 */
export function componentStructureMessage(bom: BomDetail | null, sections: BomSectionInput[]) {
  const structure = bom?.component_structure;
  if (!bom || !structure?.required || !structure.pending) return '';
  const importedPending = bom.sections.some(
    section => section.title.trim() !== '裁剪明细' && section.lines.some(line => hasImportedPiece(section, line))
  );
  const hasLegacyPieces = sections.some(
    section => section.title === '裁剪明细' && section.lines.some(line => !line.component_kind)
  );
  return hasLegacyPieces || importedPending ? structure.message : '部位与裁片已调整，请保存后重新确认 BOM。';
}
