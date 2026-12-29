/** 从 Excel 复制的格子：按从哪一列开始贴，对到颜色、数量、件数、单价 */
export const PASTE_COLUMNS = ['color', 'quantity', 'cartons', 'unit_price'] as const;
export type PasteColumn = (typeof PASTE_COLUMNS)[number];
export type PastedRow = Partial<Record<PasteColumn, string>>;

export interface PasteResult {
  rows: PastedRow[];
  /** 认不出的格子，行和列都从 1 数，原文留在 text */
  errors: { row: number; column: number; text: string }[];
}

/** 去掉千分位、货币符号和空格；不是数字的返回 null，不当成 0 */
export function cleanNumber(text: string, whole: boolean): string | null {
  const value = text.replace(/[,，¥￥\s元]/g, '');
  const pattern = whole ? /^\d+(?:\.0+)?$/ : /^\d+(?:\.\d+)?$/;
  if (!pattern.test(value)) return null;
  return whole ? String(Number(value)) : value;
}

/** Excel 里带换行的格子会加上引号，要当成一格 */
function splitCells(text: string): string[][] {
  const rows: string[][] = [['']];
  let quoted = false;
  const source = text.replace(/\r\n?/g, '\n').replace(/\n$/, '');
  for (let index = 0; index < source.length; index += 1) {
    const char = source[index];
    const row = rows[rows.length - 1];
    if (char === '"' && (quoted || row[row.length - 1] === '')) {
      if (quoted && source[index + 1] === '"') {
        row[row.length - 1] += '"';
        index += 1;
      } else quoted = !quoted;
    } else if (char === '\t' && !quoted) row.push('');
    else if (char === '\n' && !quoted) rows.push(['']);
    else row[row.length - 1] += char;
  }
  return rows;
}

/** 空格子照样占位，贴过去就是清空；认不出的原文也贴过去，页面标红，不悄悄跳过 */
export function parsePastedLines(text: string, start: PasteColumn = 'color'): PasteResult {
  const columns = PASTE_COLUMNS.slice(PASTE_COLUMNS.indexOf(start));
  const errors: PasteResult['errors'] = [];
  const cells = splitCells(text);
  while (cells.length && cells[cells.length - 1].every(cell => !cell.trim())) cells.pop();
  const width = Math.max(0, ...cells.map(row => row.length));
  const rows = cells.map((source, rowIndex) => {
    const row: PastedRow = {};
    columns.slice(0, width).forEach((column, index) => {
      const cell = source[index]?.trim() ?? '';
      const value = column === 'color' || !cell ? cell : cleanNumber(cell, column === 'quantity');
      if (value === null) errors.push({ row: rowIndex + 1, column: index + 1, text: cell });
      row[column] = value ?? cell;
    });
    return row;
  });
  return { rows, errors };
}

/** 只有一格的粘贴照常贴进输入框 */
export const isTable = (text: string) => /[\t\n]/.test(text.replace(/\r?\n$/, ''));
