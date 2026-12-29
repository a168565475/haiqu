import { isTimes, isUnitPrice, plainPrice, wageTotal } from '@/utils/wage-total';
import type { OperationSchemeRow } from '@/types/operationScheme';

/** 方案表格里的一行；还没保存过的没有 id */
export interface EditorRow {
  key: number;
  id?: string;
  name: string;
  price: string;
  times: string;
}

let nextKey = 0;
export function newRow(values: Partial<Omit<EditorRow, 'key'>> = {}): EditorRow {
  nextKey += 1;
  return { name: '', price: '', times: '1', ...values, key: nextKey };
}

export const savedRow = (row: OperationSchemeRow, keepId = true) =>
  newRow({
    id: keepId ? row.id : undefined,
    name: row.name,
    price: plainPrice(row.unit_price),
    times: String(row.times_per_product ?? 1)
  });

export const rowTotal = (row: EditorRow) => wageTotal(row.price, row.times);
export const isBlank = (row: EditorRow) => !row.name.trim() && !row.price.trim();

const isNumber = (text: string | undefined) => /^\d*\.?\d+$/.test(text ?? '');

/** Excel 粘过来是用制表符分的列；第一列是序号就去掉 */
function tableCells(line: string) {
  const cells = line.split('\t').map(cell => cell.trim());
  if (cells.length > 1 && /^\d+$/.test(cells[0]!) && cells[1] && !isNumber(cells[1])) cells.shift();
  const [name = '', price = '', times = ''] = cells;
  return newRow({ name, price, times: times || '1' });
}

/** 手打的一行：“铆交叉 0.04 3”，最后一个或两个数字是单价和次数 */
function typedLine(line: string) {
  const words = line.trim().split(/\s+/);
  const numbers: string[] = [];
  while (words.length > 1 && numbers.length < 2 && isNumber(words.at(-1))) numbers.unshift(words.pop()!);
  const [price = '', times = '1'] = numbers;
  return newRow({ name: words.join(' '), price, times });
}

export const parseRows = (text: string) =>
  text
    .split(/\r?\n/)
    .filter(line => line.trim())
    .map(line => (line.includes('\t') ? tableCells(line) : typedLine(line)));

function rowProblem(row: EditorRow, where: string, priced: boolean) {
  if (!row.name.trim()) return `${where}没填工序名称。`;
  if (!priced) return '';
  if (row.price.trim() && !isUnitPrice(row.price)) return `${where}的单价只能填数字，最多四位小数，比如 0.04。`;
  return isTimes(row.times) ? '' : `${where}的次数要填 1 或更大的整数。`;
}

/** 保存前检查，说清是第几行；管材工序没有单价 */
export function rowsProblem(rows: EditorRow[], priced: boolean) {
  const filled = rows.map((row, index) => ({ row, where: `第 ${index + 1} 行` })).filter(({ row }) => !isBlank(row));
  if (!filled.length) return '至少填一道工序。';
  const names = filled.map(({ row }) => row.name.trim());
  const repeated = names.find((name, index) => name && names.indexOf(name) !== index);
  if (repeated) return `“${repeated}”重复了，同一个方案里只留一行。`;
  return filled.map(({ row, where }) => rowProblem(row, where, priced)).find(Boolean) ?? '';
}

export const rowsInput = (rows: EditorRow[], priced: boolean) =>
  rows
    .filter(row => !isBlank(row))
    .map(({ id, name, price, times }) => ({
      ...(id ? { id } : {}),
      name: name.trim(),
      unit_price: priced && price.trim() ? price.trim() : null,
      times_per_product: priced && price.trim() ? Number(times) : null
    }));
