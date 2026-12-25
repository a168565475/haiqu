import { watch } from 'vue';
import { useAssistantDraft } from '@/components/assistant/use-assistant-draft';
import type { AssistantDraftContent } from '@/types/assistant';
import { isWeightLine } from '../order-form/line-quantity';
import { taskDraft } from './task-lines';
import type { TaskLineDraft } from './task-lines';
import type { TaskOrder } from './use-task-order';

/** 列名 → 标记用的格子和它现在的值 */
const cells: Record<string, [field: string, value: (line: TaskLineDraft) => string]> = {
  物料: ['line', () => ''],
  交期: ['delivery', line => line.delivery_date],
  本次数量: ['quantity', line => line.actual_purchase_quantity]
};

type DraftItem = AssistantDraftContent['lines'][number];

/** 智能体给的编号可能是采购单的行，也可能是还没建采购单时的 BOM 行；几条 BOM 行会合成一行 */
const matches = (line: TaskLineDraft, item: DraftItem) =>
  line.purchase_group_line_id === item.key ||
  Boolean(line.task_line.source_snapshot.source_contributions?.some(row => row.bom_line_id === item.key));

/** 把智能体备好的数量和交期填进采购单。单价和供应商不填 */
export function useDraftFill(order: TaskOrder) {
  const assistantDraft = useAssistantDraft();
  const { headline, elsewhere, mark, isFilled } = assistantDraft;

  /** 只动还是页面默认值的格子，他填过的不碰 */
  function fillLine(line: TaskLineDraft, items: DraftItem[]) {
    const id = line.purchase_group_line_id!;
    const untouched = taskDraft(line.task_line, line.extra);
    mark(id, 'line', '');
    const quantities = items.flatMap(item => (item.quantity ? [Number(item.quantity)] : []));
    if (quantities.length && (!line.raw_bar_length_m || isWeightLine(line))) {
      const quantity = String(Number(quantities.reduce((sum, value) => sum + value, 0).toFixed(4)));
      if (line.actual_purchase_quantity === untouched.actual_purchase_quantity)
        line.actual_purchase_quantity = quantity;
      mark(id, 'quantity', quantity);
    }
    const day = items.find(item => item.delivery_date)?.delivery_date;
    if (day) {
      line.delivery_date ||= day;
      mark(id, 'delivery', day);
    }
  }

  async function fillDraft() {
    if (!assistantDraft.id.value || !order.page.value) return;
    const content = await assistantDraft.load();
    if (!content) return;
    if (content.task_number !== order.page.value.task_number) {
      headline.value = '智能体备好的内容不是这张任务单的，这一页没有填。';
      elsewhere.value = content.path;
      return;
    }
    const chosen = order.taskLines.value.flatMap(line => {
      const items = content.lines.filter(item => matches(line, item));
      return items.length ? [{ line, items }] : [];
    });
    chosen.forEach(({ line, items }) => fillLine(line, items));
    headline.value = chosen.length
      ? `智能体替你选了 ${chosen.length} 种料，有底色的格子是它填的。请逐项核对供应商和单价，填全的行才会下单。`
      : '智能体没有替你填内容。';
  }

  /** 表格的格子样式：没有草稿时不读任何行 */
  function draftCellClass({ row, column }: { row: unknown; column: { label?: string } }): string {
    const cell = assistantDraft.filled.size ? cells[column.label ?? ''] : undefined;
    if (!cell) return '';
    const [field, value] = cell;
    const line = row as TaskLineDraft;
    return isFilled(line.purchase_group_line_id ?? '', field, () => value(line)) ? 'is-assistant-filled' : '';
  }

  watch(
    () => order.page.value?.suppliers.length,
    (count, before) => {
      if (assistantDraft.id.value && before !== undefined && Number(count) > before) assistantDraft.reportSaved();
    }
  );

  return { assistantDraft, fillDraft, draftCellClass };
}
