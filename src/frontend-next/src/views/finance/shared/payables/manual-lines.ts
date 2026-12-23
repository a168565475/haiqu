import type { ManualPayableInputLine } from '@/types/financeManualPayables';
import { moneyCents, moneyText, totalCents } from '../../goodsAmounts';

export type CellKey = Exclude<keyof ManualPayableInputLine, 'line_number'>;

interface EntryColumn {
  key: CellKey;
  label: string;
  required?: boolean;
  numeric?: boolean;
  placeholder?: string;
}

export const columns: EntryColumn[] = [
  { key: 'task_number', label: '生产任务单号', placeholder: '如 HT26205' },
  { key: 'item_name', label: '品名', required: true },
  { key: 'specification', label: '规格' },
  { key: 'quantity', label: '数量', required: true, numeric: true },
  { key: 'unit', label: '单位', required: true, placeholder: '支/米' },
  { key: 'unit_price', label: '单价', numeric: true },
  { key: 'amount', label: '金额', numeric: true }
];

export const newLine = (): ManualPayableInputLine => ({
  line_number: 0,
  task_number: '',
  item_name: '',
  specification: '',
  quantity: '',
  unit: '',
  unit_price: null,
  amount: null
});

export const isFilled = (line: ManualPayableInputLine) => columns.some(({ key }) => line[key]?.trim());

/** 「.5」「3.」这类写法补成规范的小数 */
export const decimalText = (value: string | null) =>
  (value ?? '')
    .trim()
    .replace(/^\.(?=\d)/, '0.')
    .replace(/^(\d+)\.$/, '$1');

/** 最多 14 位整数、4 位小数，放大一万倍后按整数算 */
export function scaledValue(value: string | null): bigint | null {
  const matched = /^(\d{1,14})(?:\.(\d{1,4}))?$/.exec(decimalText(value));
  return matched ? BigInt(matched[1] + (matched[2] ?? '').padEnd(4, '0')) : null;
}

/** 原单手填金额优先；否则数量乘单价，逐行四舍五入到分 */
export function lineAmount(line: ManualPayableInputLine): string | null {
  if (line.amount?.trim()) return decimalText(line.amount);
  const quantity = scaledValue(line.quantity);
  const price = scaledValue(line.unit_price);
  if (!quantity || price === null) return null;
  return moneyText((quantity * price + 500_000n) / 1_000_000n);
}

export function summarize(lines: ManualPayableInputLine[]) {
  const amounts = lines.map(lineAmount).filter((value): value is string => value !== null);
  return { pending: lines.length - amounts.length, cents: totalCents(amounts) };
}

/** 一行里第一个不合要求的单元格 */
export function lineIssue(
  line: ManualPayableInputLine,
  confirming: boolean
): { field: CellKey; message: string } | undefined {
  if (!line.item_name.trim()) return { field: 'item_name', message: '请填写品名。' };
  if (!scaledValue(line.quantity)) {
    return { field: 'quantity', message: '数量须大于 0，最多 14 位整数、4 位小数。' };
  }
  if (!line.unit.trim()) return { field: 'unit', message: '请填写单位。' };
  if (line.unit_price?.trim() && scaledValue(line.unit_price) === null) {
    return { field: 'unit_price', message: '单价须为非负数，最多 14 位整数、4 位小数。' };
  }
  const amount = lineAmount(line);
  if (amount !== null && moneyCents(amount) === null) {
    return { field: 'amount', message: '金额须为非负数，最多 20 位整数、2 位小数。' };
  }
  if (confirming && amount === null) {
    return { field: 'unit_price', message: '请补齐单价或金额后再确认，也可以先保存应付。' };
  }
  return undefined;
}

export const submitLines = (lines: ManualPayableInputLine[]): ManualPayableInputLine[] =>
  lines.map((line, index) => ({
    ...line,
    line_number: index + 1,
    quantity: decimalText(line.quantity),
    unit_price: decimalText(line.unit_price) || null,
    amount: lineAmount(line)
  }));

/**
 * 拆开从 Excel 复制的内容。含换行、制表符的单元格会带双引号，这里换成空格；
 * 双引号不成对时返回空。
 */
export function clipboardRows(text: string): string[][] | null {
  const source = text.replace(/\r\n?/g, '\n').replace(/\n$/, '');
  const rows: string[][] = [[]];
  // 依次取：带引号的单元格，或到下一个分隔符为止的普通内容
  const cell = /(?:"((?:[^"]|"")*)"([^\t\n]*)|([^\t\n]*))(\t|\n|$)/y;
  let ended = false;
  while (!ended) {
    const matched = cell.exec(source);
    if (!matched || (matched[3] ?? '').startsWith('"')) return null;
    const quoted = matched[1]?.replaceAll('""', '"').replace(/[\t\n]/g, ' ');
    rows[rows.length - 1].push(quoted === undefined ? matched[3] : quoted + matched[2]);
    if (matched[4] === '\n') rows.push([]);
    ended = matched[4] === '';
  }
  return rows;
}

/** 数字列去掉货币符号和千分位 */
export function pastedValue(cell: string, numeric?: boolean) {
  const value = cell.trim();
  if (!numeric) return value;
  const plain = value.replace(/^[¥￥]\s*/, '');
  return /^\d{1,3}(,\d{3})+(\.\d+)?$/.test(plain) ? plain.replaceAll(',', '') : plain;
}
