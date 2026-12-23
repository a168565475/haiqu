import type { MaterialIssue, SewingSetCount } from '@/types/materialIssue';
import { isDirectLine } from '../material-issues/materialIssueDisplay';
import { isPublicLine, isSewingIssue } from './issue-lines';

const filledCounts = (counts: SewingSetCount[] | undefined, prefix = '') =>
  (counts || [])
    .filter(item => item.count !== null && item.count !== undefined)
    .map(item => `${prefix}${item.label} ${item.count}`);

/** 本次参考数量：车缝按颜色，装配按管材和车缝，其余只有一个数 */
export function referenceText(issue: MaterialIssue): string {
  const { sewing_set_counts: sewing, sewing_piece_set_counts: pieces, assembly_set_counts: assembly } = issue;
  let counts: string[] = [];
  if (pieces) counts = [...filledCounts(sewing, '辅料'), ...filledCounts(pieces, '裁片')];
  else if (sewing?.length) counts = filledCounts(sewing);
  else if (assembly) {
    counts = [
      issue.reference_set_count ? `原材料 ${issue.reference_set_count}` : '',
      assembly.pipe ? `管材 ${assembly.pipe}` : '',
      ...filledCounts(assembly.sewing, '车缝')
    ].filter(Boolean);
  }
  if (counts.length) return counts.join('、');
  if (issue.reference_set_count === null || issue.reference_set_count === undefined) return '';
  return `${issue.reference_set_count} ${issue.assembly_products ? '套' : issue.product?.unit || ''}`.trim();
}

/** 说明这张单对库存的影响 */
export function stockEffect(issue: MaterialIssue): string {
  const semiLines = issue.lines.filter(line => line.line_type === 'SEMI');
  if (semiLines.some(isDirectLine)) return '车间直交记录实物交接；库存来源按明细扣库。';
  if (issue.status === 'ISSUED') {
    const source = issue.stock_mode === 'PUBLIC_V2' ? '已从公共库存扣减。' : '已扣减库存。';
    return semiLines.length ? `${source}${isSewingIssue(issue) ? '裁片' : '半成品'}领用不重复扣原料。` : source;
  }
  if (issue.status === 'RETURNED') return '已退回，未扣库存。';
  return issue.lines.some(line => line.line_type === 'RAW' && line.section_code === 'PACKAGING')
    ? '本次可领已扣除其他占用，包材还受整单剩余需求限制。'
    : '本次可领按扣除其他占用后的合格库存计算。';
}

/** 半成品表下方的计量和扣库说明 */
export function semiNote(issue: MaterialIssue): string {
  const semiLines = issue.lines.filter(line => line.line_type === 'SEMI');
  const recorded = issue.status === 'ISSUED' ? '表内库存及扣库数量为本单出库时记录。' : '';
  if (isSewingIssue(issue)) return `库存领料扣裁片库存，裁剪车间直交不扣库存。${recorded}`;
  if (semiLines.some(line => isPublicLine(issue, line))) {
    return `半成品按各行单位填写正整数，库存领料扣半成品库存，车间直交不扣库存。${recorded}`;
  }
  return `管材半成品按正整数支领取，裁片按正整数套领取。只扣半成品库存，不扣原材料根数和米数。${recorded}`;
}
