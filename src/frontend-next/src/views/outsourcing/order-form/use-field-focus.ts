import { nextTick } from 'vue';
import type { FormState } from './use-form-state';
import type { PrintPieces } from './use-print-pieces';

/** 连续录入时的焦点：选完任务展开产品，选完加工厂到日期，选完日期到第一格单价，回车到下一格单价 */
export function useFieldFocus(state: FormState, pieces: PrintPieces) {
  const { entry, locked, formLocked, canCreate, dialog } = state;
  const { taskSelect, productSelect, returnDateField, planWorkspace } = state;

  const checkedOnly = entry.sewingEntry ? 'tr:has(.sewing-part-check:checked) ' : '';
  const priceInputSelector = `${checkedOnly}.line-price input:not(:disabled)`;

  async function openPlanSelect(field: 'task' | 'product') {
    await nextTick();
    const disabled = field === 'task' ? locked.value : formLocked.value;
    if (disabled || !canCreate.value || dialog.value || pieces.piecePickerVisible.value) return;
    const select = field === 'task' ? taskSelect.value : productSelect.value;
    select?.focus?.();
    if (!select?.expanded) select?.toggleMenu?.();
  }

  async function highlightTaskMatch(event: Event) {
    if (event instanceof InputEvent && event.isComposing) return;
    await nextTick();
    const select = taskSelect.value;
    // 从“无匹配数据”直接粘贴有效单号时，组件可能仍未高亮任何可见项。
    if (select?.expanded && select.filteredOptionsCount && !select.hoverOption?.visible) select.navigateOptions('next');
  }

  function focusReturnDate() {
    nextTick(() => returnDateField.value?.control?.focus());
  }

  function focusFirstPrice() {
    // 用方向键在日历内移动也会更新日期，等选定收起后再转移焦点。
    if (returnDateField.value?.control?.getAttribute('aria-expanded') === 'true') return;
    // 喷塑多款时首表是合计表，不能跳到下方收起的分款明细。
    const table = planWorkspace.value?.querySelector('.plan-table');
    const first = table?.querySelector<HTMLInputElement>(priceInputSelector);
    first?.focus();
    first?.select();
  }

  function focusNextPrice(event: Event) {
    const { target } = event;
    if ((event as KeyboardEvent).isComposing || !(target instanceof HTMLInputElement)) return;
    event.preventDefault();
    const prices = Array.from(target.closest('table')!.querySelectorAll<HTMLInputElement>(priceInputSelector));
    const next = prices[prices.indexOf(target) + 1];
    next?.focus();
    next?.select();
  }

  return { openPlanSelect, highlightTaskMatch, focusReturnDate, focusFirstPrice, focusNextPrice };
}

export type FieldFocus = ReturnType<typeof useFieldFocus>;
