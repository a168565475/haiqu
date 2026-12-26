import { compactDecimal } from '@/utils/compactDecimal';
import { pipeMeters } from '@/utils/pipeQuantities';
import type { PurchaseSetPricing } from '@/types/purchaseOrder';
import type { PurchaseProblemReason, PurchaseSkipReason, TaskOrderLine, TaskOrderLineInput } from '@/types/taskOrder';
import { groupDraft } from '../order-form/group-lines';
import { isPositiveDecimal, isWeightLine } from '../order-form/line-quantity';
import type { PurchaseLineDraft } from '../order-form/types';

/** 采购明细里的一个物料：来源资料、填写内容，加上带出的上次采购 */
export interface TaskLineDraft extends PurchaseLineDraft {
  task_line: TaskOrderLine;
  extra: boolean;
}

export const skipReasons: Record<PurchaseSkipReason, string> = {
  IN_STOCK: '有库存',
  SUPPLIED: '客供或外供',
  BOUGHT_OFFLINE: '线下已买',
  OTHER: '其他'
};

export const problemReasons: Record<PurchaseProblemReason, string> = {
  QUANTITY: '用量不对',
  SPECIFICATION: '规格没法下单',
  MATERIAL: '物料选错',
  OTHER: '其他'
};

/** 待下单：没买够、没标不买、没标有问题、BOM 也没在改的行 */
export const isPending = (line: TaskOrderLine) =>
  !line.is_ordered && !line.skip_reason && !line.problem_reason && !line.blocked_reason;

/** 用户能改的内容，用来判断有没有改过、刷新后要不要接着用 */
export function editable(line: TaskLineDraft) {
  return {
    supplier_id: line.supplier_id,
    delivery_date: line.delivery_date,
    actual_bar_count: line.actual_bar_count,
    actual_purchase_quantity: line.actual_purchase_quantity,
    unit_price: line.unit_price,
    set_pricing: (line.set_pricing ?? null) as PurchaseSetPricing | null,
    extra: line.extra
  };
}

/** 存过的用存的；没存过的带出这个物料上次的供应商和单价，数量默认是还没买的量 */
export function taskDraft(line: TaskOrderLine, extra = Boolean(line.terms.extra)): TaskLineDraft {
  const draft: TaskLineDraft = { ...groupDraft(line), task_line: line, extra };
  const { terms, last_purchase: last } = line;
  if (extra) Object.assign(draft, { actual_purchase_quantity: '', actual_bar_count: '' });
  if (Object.keys(terms).some(key => key !== 'extra')) {
    draft.supplier_id = terms.supplier_id ?? null;
    draft.unit_price = compactDecimal(terms.unit_price, '');
  } else if (last) {
    draft.supplier_id = last.supplier_id;
    draft.unit_price = compactDecimal(last.unit_price, '');
  }
  draft.delivery_date = terms.delivery_date ?? '';
  draft.set_pricing = terms.set_pricing ?? null;
  if (terms.actual_bar_count && draft.raw_bar_length_m && !isWeightLine(draft)) {
    draft.actual_bar_count = String(terms.actual_bar_count);
    draft.actual_purchase_quantity = pipeMeters(draft.actual_bar_count, draft.raw_bar_length_m);
  } else if (terms.actual_purchase_quantity) {
    draft.actual_purchase_quantity = compactDecimal(terms.actual_purchase_quantity, '');
  }
  return draft;
}

/** 定尺管材只交根数，其他交数量；按套计价的行没有单价 */
export function lineInput(line: TaskLineDraft): TaskOrderLineInput {
  const byBar = Boolean(line.raw_bar_length_m) && !isWeightLine(line);
  return {
    id: line.purchase_group_line_id!,
    supplier_id: line.supplier_id || null,
    delivery_date: line.delivery_date || null,
    actual_purchase_quantity: byBar ? null : line.actual_purchase_quantity.trim() || null,
    actual_bar_count: byBar && line.actual_bar_count ? Number(line.actual_bar_count) : null,
    unit_price: line.set_pricing ? null : line.unit_price.trim() || null,
    set_pricing: line.set_pricing ?? null,
    extra: line.extra
  };
}

/** 填了但格式不对的，保存前就要说清楚，不能悄悄丢掉 */
export function formatError(line: TaskLineDraft, quantity: string): string {
  if (line.actual_purchase_quantity.trim() && !isPositiveDecimal(quantity)) return '数量要大于 0，最多 4 位小数';
  if (!line.set_pricing && line.unit_price.trim() && !isPositiveDecimal(line.unit_price)) {
    return '单价要大于 0，最多 4 位小数';
  }
  return '';
}

export function missingTerms(line: TaskLineDraft, quantity: string): string[] {
  return [
    line.supplier_id ? '' : '供应商',
    isPositiveDecimal(quantity) ? '' : '数量',
    line.set_pricing || isPositiveDecimal(line.unit_price) ? '' : '单价',
    line.delivery_date ? '' : '交期'
  ].filter(Boolean);
}

const unitText = (line: TaskOrderLine) => (line.source_unit_text === 'KG' ? 'kg' : line.source_unit_text);

/** BOM 算出来要买的量 */
export const demandText = (line: TaskOrderLine) => `${compactDecimal(line.required_quantity)} ${unitText(line)}`;

/** 还要买多少：买过一部分的只算剩下的 */
export const remainingText = (line: TaskOrderLine) =>
  `${compactDecimal(line.remaining_purchase_quantity ?? line.required_quantity)} ${unitText(line)}`;

/** 下过单又回到采购明细的行，在建议采购量的气泡里说明差额怎么来的 */
export const orderedNote = (line: TaskOrderLine) =>
  Number(line.purchased_quantity) > 0
    ? `已下单 ${compactDecimal(line.purchased_quantity)} ${unitText(line)}，BOM 一共要 ${demandText(line)}`
    : '';

/** 填供应商或单价时的气泡：上次跟谁买的、多少钱、哪天 */
export function lastPurchaseFields(line: TaskLineDraft, priceUnit: string) {
  const last = line.task_line.last_purchase;
  if (!last) return [];
  return [
    {
      key: 'price',
      label: '上次单价',
      value: last.unit_price ? `${compactDecimal(last.unit_price)} ${priceUnit}` : '按套计价'
    },
    { key: 'supplier', label: '供应商', value: last.supplier_name },
    { key: 'day', label: '下单日期', value: last.ordered_on },
    ...(last.same_specification ? [] : [{ key: 'note', label: '注意', value: '是同品名的其他规格，请核对单价' }])
  ];
}

/** 单价是从别的规格带出来的，还没改过 */
export function isOtherSpecificationPrice(line: TaskLineDraft): boolean {
  const last = line.task_line.last_purchase;
  if (!last || last.same_specification || !last.unit_price || line.set_pricing) return false;
  return line.unit_price === compactDecimal(last.unit_price, '');
}

/** 物料在 BOM 里的分类：管材类、五金件、塑料件类…… */
export const categoryOf = (line: TaskLineDraft) => line.section_title.trim() || '其他';

export const setOf = (line?: TaskLineDraft) => line?.set_pricing?.anchor_id ?? '';
export const isSameSet = (a: TaskLineDraft, b: TaskLineDraft) => Boolean(setOf(a)) && setOf(a) === setOf(b);
const isAnchor = (line: TaskLineDraft) => setOf(line) === line.purchase_group_line_id;
/** 和这一行配成一套的料，带上发起按套计价的那一行 */
export function setMembers(lines: TaskLineDraft[], line: TaskLineDraft) {
  const members = lines.filter(item => isSameSet(item, line));
  return { members, anchor: members.find(isAnchor) ?? members[0] };
}

/** 按套计价时能选的料：只列同一个分类的；以前跨分类配好的那一套，里面的料照样列出来，好改 */
export function setChoices(lines: TaskLineDraft[], id: string): TaskLineDraft[] {
  const source = lines.find(line => line.purchase_group_line_id === id);
  if (!source) return [];
  return lines.filter(
    line => categoryOf(line) === categoryOf(source) || (setOf(source) && setOf(line) === setOf(source))
  );
}

/** 一套里标了几样不买，剩下的凑不成一套就各自填单价，和后端同一条规则 */
export function dropBrokenSets(lines: TaskLineDraft[]) {
  const broken = lines.filter(line => {
    const members = lines.filter(item => setOf(item) === setOf(line));
    return setOf(line) && (members.length < 2 || !members.some(isAnchor));
  });
  for (const line of broken) line.set_pricing = null;
}

/** 排好以后，一套占连着的几行：从第几行起、共几行，哪一行带着整套的价 */
export interface SetSpan {
  start: number;
  size: number;
  anchor: TaskLineDraft;
}
export function setSpan(lines: TaskLineDraft[], index: number): SetSpan | null {
  if (!setOf(lines[index])) return null;
  const { members, anchor } = setMembers(lines, lines[index]);
  return { start: lines.indexOf(members[0]), size: members.length, anchor };
}

/** 表格里的行：每个分区一行标题，下面是这个分区的物料 */
export interface SectionRow {
  key: string;
  title: string;
  lines: TaskLineDraft[];
}
export interface MaterialRow {
  key: string;
  line: TaskLineDraft;
  /** 在全部物料里排第几，键盘上下移动按它走 */
  index: number;
  isLast: boolean;
  /** 跟着整套挪过来的物料，写明它本来的分区 */
  movedFrom: string;
  set: SetSpan | null;
}
export type PendingRow = SectionRow | MaterialRow;

/** 每一行归在哪个分区标题下。跨分区的一套整套归到发起那一行的分区 */
export const sectionTitles = (lines: TaskLineDraft[]) =>
  lines.map((line, index) => categoryOf(setSpan(lines, index)?.anchor ?? line));
export const isSectionRow = (row: PendingRow): row is SectionRow => 'title' in row;

/** 行已经按分区排好，每换一个分区插一行标题 */
export function sectionRows(lines: TaskLineDraft[]): PendingRow[] {
  const sets = lines.map((_, index) => setSpan(lines, index));
  const titles = sectionTitles(lines);
  return lines.flatMap((line, index) => {
    const title = titles[index];
    const row = {
      key: line.purchase_group_line_id!,
      line,
      index,
      isLast: titles[index + 1] !== title,
      movedFrom: categoryOf(line) === title ? '' : categoryOf(line),
      set: sets[index]
    };
    if (titles[index - 1] === title) return [row];
    return [{ key: `section:${title}`, title, lines: lines.filter((_, position) => titles[position] === title) }, row];
  });
}
