import { watch } from 'vue';
import { useAssistantDraft } from '@/components/assistant/use-assistant-draft';
import type { AssistantDraftContent } from '@/types/assistant';
import { groupDraft, sectionTitle } from './group-lines';
import type { PurchaseLineDraft } from './types';
import type { FormState } from './use-form-state';
import type { Sections } from './use-sections';

/** 列名 → 标记用的格子和它现在的值 */
const cells: Record<string, [field: string, value: (line: PurchaseLineDraft) => string]> = {
  物料: ['line', () => ''],
  采购交期: ['delivery', line => line.delivery_date],
  实际采购数量: ['quantity', line => line.actual_purchase_quantity]
};

/** 把智能体备好的内容填进采购页：第一步选产品，第二步填数量和交期。单价和供应商不填 */
export function useDraftFill(state: FormState, sections: Sections) {
  const { route, isBatchMode, isDetailStep, group, allLines, selectedBomIds, selectedSections, sectionPickerOpen } =
    state;
  const assistantDraft = useAssistantDraft();
  const { headline, elsewhere, mark, isFilled } = assistantDraft;

  function chooseProducts(content: AssistantDraftContent) {
    const wanted = selectedBomIds.value.filter(id => content.bom_ids.includes(id));
    if (content.group_id || !wanted.length) {
      headline.value = content.group_id ? '这些料已经建了采购需求，要到那一页填。' : '智能体没有替你选产品，请自己选。';
      elsewhere.value = content.group_id ? content.path : '';
      return;
    }
    selectedBomIds.value = wanted;
    headline.value = '智能体替你选好了生产订单和产品。请核对后点“下一步”，它会接着填明细。';
  }

  /** 只动还是页面默认值的格子，他填过的不碰；本机存着的就是智能体填的那个值时，照样标出来 */
  function fillLine(line: PurchaseLineDraft, item: AssistantDraftContent['lines'][number]) {
    const { quantity, delivery_date: day } = item;
    const untouched = groupDraft(line.batch_source!);
    mark(item.key, 'line', '');
    if (quantity && !line.actual_bar_count) {
      if (line.actual_purchase_quantity === untouched.actual_purchase_quantity)
        line.actual_purchase_quantity = quantity;
      mark(item.key, 'quantity', quantity);
    }
    if (day) {
      line.delivery_date ||= day;
      mark(item.key, 'delivery', day);
    }
  }

  function showSections(lines: PurchaseLineDraft[]) {
    const titles = lines.map(sectionTitle);
    if (sectionPickerOpen.value) sections.applySections([...new Set(titles)]);
    else if (selectedSections.value) sections.applySections([...new Set([...selectedSections.value, ...titles])]);
  }

  function fillLines(content: AssistantDraftContent) {
    if (content.group_id !== route.params.groupId) {
      headline.value = '智能体备好的内容不在这张采购需求里，这一页没有填。';
      elsewhere.value = content.path;
      return;
    }
    const chosen = content.lines.flatMap(item => {
      const line = allLines.value.find(row => row.purchase_group_line_id === item.key);
      return line ? [{ line, item }] : [];
    });
    if (!chosen.length) {
      headline.value = '智能体没有替你填内容。';
      return;
    }
    showSections(chosen.map(({ line }) => line));
    chosen.forEach(({ line, item }) => fillLine(line, item));
    headline.value = `智能体替你选了 ${chosen.length} 种料，有底色的格子是它填的。请逐项核对，再填供应商和单价；没填单价的行不会下单。`;
  }

  async function fillDraft() {
    if (!assistantDraft.id.value) return;
    const content = await assistantDraft.load();
    if (!content) return;
    if (isBatchMode.value && group.value) fillLines(content);
    else if (!isDetailStep.value) chooseProducts(content);
    else headline.value = '采购需求没有读出来，智能体还没有填。请重新打开这一页。';
  }

  /** 表格的格子样式：没有草稿时不读任何行 */
  function draftCellClass({ row, column }: { row: PurchaseLineDraft; column: { label?: string } }): string {
    const cell = assistantDraft.filled.size ? cells[column.label ?? ''] : undefined;
    if (!cell) return '';
    const [field, value] = cell;
    return isFilled(row.purchase_group_line_id ?? '', field, () => value(row)) ? 'is-assistant-filled' : '';
  }

  // 本页保存出新的批次后报一声
  watch(
    () => group.value?.batches?.length,
    (count, before) => {
      if (assistantDraft.id.value && before !== undefined && Number(count) > before) assistantDraft.reportSaved();
    }
  );

  return { assistantDraft, fillDraft, draftCellClass };
}
