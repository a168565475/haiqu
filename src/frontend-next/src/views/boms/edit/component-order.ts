import { isPartChild } from '@/utils/bomComposition';
import type { BomLineInput, BomSectionInput } from '@/types/bom';

export const piecesOf = (part: BomLineInput, lines: BomLineInput[]) => lines.filter(line => isPartChild(line, part));

/** 裁剪明细按“部位，后面跟它的裁片”排好；没有归属的放最后。顺序本来就对时不动 */
export function groupComponents(section: BomSectionInput) {
  if (section.title !== '裁剪明细') return;
  const { lines } = section;
  const grouped = new Set(
    lines.filter(line => line.component_kind === 'SEWN_PART').flatMap(part => [part, ...piecesOf(part, lines)])
  );
  const ordered = [...grouped, ...lines.filter(line => !grouped.has(line))];
  if (ordered.some((line, index) => line !== lines[index])) lines.splice(0, lines.length, ...ordered);
}
