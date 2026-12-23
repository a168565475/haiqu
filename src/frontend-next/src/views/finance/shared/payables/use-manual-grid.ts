import { computed, nextTick, ref } from 'vue';
import { ElMessage } from 'element-plus';
import type { ManualPayableInputLine } from '@/types/financeManualPayables';
import { clipboardRows, columns, isFilled, newLine, pastedValue, summarize } from './manual-lines';
import type { CellKey } from './manual-lines';

const INITIAL_ROWS = 30;
const arrows: Record<string, [number, number]> = {
  ArrowLeft: [0, -1],
  ArrowRight: [0, 1],
  ArrowUp: [-1, 0],
  ArrowDown: [1, 0]
};

/** 像 Excel 一样录入：方向键、Tab、回车移动，可粘贴多行多列 */
export function useManualGrid(disabled: () => boolean) {
  const grid = ref<HTMLTableElement>();
  const lines = ref<ManualPayableInputLine[]>(Array.from({ length: INITIAL_ROWS }, newLine));
  const filledLines = computed(() => lines.value.filter(isFilled));
  const summary = computed(() => summarize(filledLines.value));

  async function focusCell(row: number, col: number) {
    await nextTick();
    const input = grid.value?.tBodies[0]?.rows[row]?.cells[col + 1]?.querySelector('input');
    if (!input) return;
    input.focus({ preventScroll: true });
    input.select();
    input.scrollIntoView?.({ block: 'nearest', inline: 'nearest' });
  }

  const focusField = (line: ManualPayableInputLine, field: CellKey) =>
    focusCell(
      lines.value.indexOf(line),
      columns.findIndex(column => column.key === field)
    );

  function addRows(count: number) {
    const first = lines.value.length;
    lines.value.push(...Array.from({ length: count }, newLine));
    focusCell(first, 0);
  }

  /** 按键后要去的单元格；不归表格管的按键返回空 */
  function target(event: KeyboardEvent, row: number, col: number): [number, number] | undefined {
    if (arrows[event.key]) {
      if (event.shiftKey) return undefined;
      const [down, right] = arrows[event.key];
      return [row + down, col + right];
    }
    const step = event.shiftKey ? -1 : 1;
    if (event.key === 'Enter') return [row + step, col];
    if (event.key !== 'Tab') return undefined;
    const index = row * columns.length + col + step;
    // 首尾单元格的 Tab 照常离开表格
    if (index < 0 || index >= lines.value.length * columns.length) return undefined;
    return [Math.floor(index / columns.length), index % columns.length];
  }

  function navigate(event: KeyboardEvent, row: number, col: number) {
    // 输入法选词时的按键不移动；Safari 选词结束时只能靠 229 判断
    if (disabled() || event.isComposing || event.keyCode === 229) return;
    if (event.ctrlKey || event.altKey || event.metaKey) return;
    const next = target(event, row, col);
    if (!next) return;
    event.preventDefault();
    event.stopPropagation();
    const [nextRow, nextCol] = next;
    if (event.key === 'Enter' && nextRow === lines.value.length) lines.value.push(newLine());
    if (nextRow >= 0 && nextRow < lines.value.length && nextCol >= 0 && nextCol < columns.length) {
      focusCell(nextRow, nextCol);
    }
  }

  function pasteCells(event: ClipboardEvent, row: number, col: number) {
    const text = event.clipboardData?.getData('text/plain');
    if (disabled() || !text || !/[\t\r\n]/.test(text)) return;
    event.preventDefault();
    const rows = clipboardRows(text);
    if (!rows) {
      ElMessage.warning('粘贴内容中的双引号不成对，请检查后重新复制。');
      return;
    }
    if (rows.some(cells => cells.length + col > columns.length)) {
      ElMessage.warning('粘贴列数超出表格，请重新选择起始单元格或减少列数。');
      return;
    }
    const missing = row + rows.length - lines.value.length;
    if (missing > 0) lines.value.push(...Array.from({ length: missing }, newLine));
    rows.forEach((cells, offset) => {
      const line = lines.value[row + offset];
      cells.forEach((cell, index) => {
        const { key, numeric } = columns[col + index];
        const value = pastedValue(cell, numeric);
        if (key === 'amount' || key === 'unit_price') line[key] = value || null;
        else line[key] = value;
      });
    });
  }

  return { grid, lines, filledLines, summary, focusField, addRows, navigate, pasteCells };
}
