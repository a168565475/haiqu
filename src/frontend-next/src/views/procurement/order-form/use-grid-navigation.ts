import { nextTick, shallowRef } from 'vue';
import { ElMessage } from 'element-plus';
import type { GridTerm, PurchaseLineDraft } from './types';
import { disablePastDeliveryDate } from './use-bulk-terms';
import type { BulkTerms } from './use-bulk-terms';
import type { FormState } from './use-form-state';

/** 可用键盘操作的四列，数字是从左到右的顺序；采购单页面和打样采购的列顺序不同 */
const defaultColumns = { supplier: 0, delivery: 1, quantity: 2, price: 3 };
type GridColumns = typeof defaultColumns;
const LAST_COLUMN = 3;
const supplierClipboardType = 'application/x-haiqu-supplier-id';

const arrowSteps: Record<string, [number, number]> = {
  ArrowDown: [1, 0],
  ArrowUp: [-1, 0],
  ArrowLeft: [0, -1],
  ArrowRight: [0, 1]
};

function validDeliveryDate(text: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return false;
  const date = new Date(`${text}T00:00:00`);
  return date.getDate() === Number(text.slice(-2)) && !disablePastDeliveryDate(date);
}

export function focusPipeQuantity(lineKey: string): void {
  const editor = Array.from(document.querySelectorAll<HTMLElement>('[data-pipe-editor]')).find(
    element => element.dataset.pipeEditor === lineKey
  );
  editor?.querySelector<HTMLInputElement>('input')?.focus();
}

interface GridShape {
  gridColumns: GridColumns;
  /** 一格占第几行到第几行，没有合并的格子首尾是同一行 */
  cellRows: (row: number, column: number) => { first: number; last: number };
}
const plainGrid: GridShape = { gridColumns: defaultColumns, cellRows: row => ({ first: row, last: row }) };

/** 表格像电子表格一样用：回车向下填，方向键移动，供应商和交期可复制粘贴 */
export function useGridNavigation(state: FormState, terms: BulkTerms, shape: GridShape = plainGrid) {
  const { gridColumns, cellRows } = shape;
  const { lines, options, canWriteLines, sourceLoading, saving } = state;
  const { onLineSupplierChange, onLineDeliveryChange } = terms;
  const formPage = shallowRef<HTMLElement | null>(null);
  const setFormPage = (element: unknown) => {
    formPage.value = element as HTMLElement | null;
  };

  const locked = () => !canWriteLines.value || saving.value || sourceLoading.value;

  function copyGridTerm(event: ClipboardEvent, line: PurchaseLineDraft, field: GridTerm): void {
    const data = event.clipboardData;
    if (!data) return;
    let text = line.delivery_date;
    if (field === 'supplier_id') {
      const supplier = options.value.suppliers.find(item => item.id === line.supplier_id);
      if (!supplier) return;
      text = supplier.supplier_name;
      data.setData(supplierClipboardType, supplier.id);
    }
    if (!text) return;
    data.setData('text/plain', text);
    event.preventDefault();
  }

  /** 合并的格子代表好几行，填一次每行都填上 */
  function setTerm(line: PurchaseLineDraft, field: GridTerm, value: string | null): void {
    const column = field === 'supplier_id' ? gridColumns.supplier : gridColumns.delivery;
    const { first, last } = cellRows(lines.value.indexOf(line), column);
    for (const row of lines.value.slice(first, last + 1)) {
      if (field === 'supplier_id') row.supplier_id = value;
      else row.delivery_date = value ?? '';
    }
  }

  function pasteGridTerm(event: ClipboardEvent, line: PurchaseLineDraft, field: GridTerm): void {
    const data = event.clipboardData;
    const input = event.target;
    if (!data || !(input instanceof HTMLInputElement)) return;
    if (locked() || input.disabled) {
      event.preventDefault();
      return;
    }
    const text = data.getData('text/plain').trim();
    let value = text;
    if (field === 'supplier_id') {
      const id = data.getData(supplierClipboardType);
      const matches = options.value.suppliers.filter(item => (id ? item.id === id : item.supplier_name === text));
      if (matches.length !== 1) return; // 交给下拉框搜索，采购员可以继续选。
      value = matches[0].id;
    } else if (!validDeliveryDate(text)) {
      event.preventDefault();
      ElMessage.warning('请输入今天或以后的交期，日期格式为 YYYY-MM-DD。');
      return;
    }
    event.preventDefault();
    // 收起下拉面板并结束此前的搜索或日期输入，下一次回车就能按表格规则向下填。
    if (document.activeElement === input) input.blur();
    if (field === 'supplier_id') {
      setTerm(line, field, value);
      onLineSupplierChange(line);
    } else {
      setTerm(line, field, value);
      onLineDeliveryChange(line);
    }
    input.focus({ preventScroll: true });
  }

  function fillNextGridRow(rowIndex: number, columnIndex: number): void {
    if (locked() || rowIndex < 0) return;
    const current = lines.value[rowIndex];
    const next = lines.value[cellRows(rowIndex, columnIndex).last + 1];
    if (!next) return;
    if (columnIndex === gridColumns.supplier && current.supplier_id) {
      setTerm(next, 'supplier_id', current.supplier_id);
      onLineSupplierChange(next);
    } else if (columnIndex === gridColumns.delivery && current.delivery_date) {
      setTerm(next, 'delivery_date', current.delivery_date);
      onLineDeliveryChange(next);
    }
  }

  const insideGrid = (row: number, column: number) =>
    row >= 0 && row < lines.value.length && column >= 0 && column <= LAST_COLUMN;

  async function focusGridField(rowIndex: number, columnIndex: number): Promise<void> {
    if (!insideGrid(rowIndex, columnIndex)) return;
    await nextTick();
    const field = formPage.value?.querySelector<HTMLElement>(
      `[data-grid-row="${rowIndex}"][data-grid-column="${columnIndex}"]`
    );
    const input = field?.querySelector<HTMLInputElement | HTMLButtonElement>(
      'input:not([disabled]), button[data-pipe-quantity-trigger]:not([disabled])'
    );
    if (!field || !input) return;
    field.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    input.focus({ preventScroll: true });
    if (input instanceof HTMLInputElement && !input.readOnly) input.select();
  }

  /** 光标还在文字中间时，左右键只移动光标 */
  function caretInsideText(key: string, input: HTMLInputElement | null): boolean {
    if (!input) return false;
    if (key === 'ArrowLeft') return input.selectionStart !== null && input.selectionStart > 0;
    if (key === 'ArrowRight') return input.selectionEnd !== null && input.selectionEnd < input.value.length;
    return false;
  }

  /** 按键落在可操作的控件上时返回该控件；下拉已展开时交给控件自己处理 */
  function navigableTarget(event: KeyboardEvent, columnIndex: number) {
    const { target, key } = event;
    const input = target instanceof HTMLInputElement ? target : null;
    const pipeTrigger =
      target instanceof HTMLButtonElement && target.hasAttribute('data-pipe-quantity-trigger') ? target : null;
    const control = input || pipeTrigger;
    if (!control || control.disabled || (pipeTrigger && key === 'Enter')) return null;
    const popupExpanded = Boolean(control.closest('[data-grid-field]')?.querySelector('[aria-expanded="true"]'));
    if (popupExpanded && !(columnIndex === gridColumns.delivery && ['ArrowDown', 'ArrowUp'].includes(key))) return null;
    return { input };
  }

  function handleGridNavigation(event: KeyboardEvent, rowIndex: number, columnIndex: number): void {
    if (event.isComposing || event.keyCode === 229 || event.altKey || event.ctrlKey || event.metaKey) return;
    const target = navigableTarget(event, columnIndex);
    if (!target) return;

    // 回车会把值填到下一格，两格可能就此合并，所以先记下现在占的行
    const { first, last } = cellRows(rowIndex, columnIndex);
    let step = arrowSteps[event.key];
    if (event.key === 'Enter') {
      if (!event.shiftKey && [gridColumns.supplier, gridColumns.delivery].includes(columnIndex)) {
        fillNextGridRow(rowIndex, columnIndex);
        // 末行也消费回车，避免重新展开选择框或触发表单默认动作。
        event.preventDefault();
        event.stopPropagation();
      }
      step = [event.shiftKey ? -1 : 1, 0];
    }
    if (!step || caretInsideText(event.key, target.input)) return;

    const targetRow = step[0] > 0 ? last + 1 : first + step[0];
    const targetColumn = columnIndex + step[1];
    if (!insideGrid(targetRow, targetColumn)) return;
    event.preventDefault();
    event.stopPropagation();
    focusGridField(cellRows(targetRow, targetColumn).first, targetColumn);
  }

  return {
    gridColumns,
    setFormPage,
    setTerm,
    copyGridTerm,
    pasteGridTerm,
    fillNextGridRow,
    focusGridField,
    handleGridNavigation
  };
}
