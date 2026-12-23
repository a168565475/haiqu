import type { DirectoryAmount, DirectoryKind, DirectoryYear } from '@/types/financeLedgerDirectory';

export const years = ['2024', '2025', '2026'];
export const months = Array.from({ length: 12 }, (_, index) => String(index + 1).padStart(2, '0'));
export const paymentMonths = ['11', '12'];
export const monthKey = (month: string) => `2026-${month}`;

interface Metric {
  key: 'goods' | 'invoiced' | 'paid' | 'balance';
  label: string;
  kind: DirectoryKind;
  /** 原表自己写的合计，与逐笔核对的结果不同时一并列出 */
  original?: 'source_goods' | 'source_paid' | 'source_balance';
}

export const metrics: Metric[] = [
  { key: 'goods', label: '货款', kind: 'goods', original: 'source_goods' },
  { key: 'invoiced', label: '开票', kind: 'invoice' },
  { key: 'paid', label: '实付', kind: 'payment', original: 'source_paid' },
  { key: 'balance', label: '余额', kind: 'balance', original: 'source_balance' }
];

const moneyFormat = new Intl.NumberFormat('zh-CN', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
  signDisplay: 'negative'
});

/** 原表金额只用于显示：传文字给格式化工具，按十进制精确取整，不经过浮点数 */
export function money(value: DirectoryAmount) {
  if (value === null) return '—';
  return Number.isFinite(Number(value)) ? moneyFormat.format(value as Intl.StringNumericLiteral) : value;
}

export const differentAmounts = (first: DirectoryAmount, second: DirectoryAmount) =>
  money(first ?? '0') !== money(second ?? '0');

export function originalAmount(row: DirectoryYear, metric: Metric) {
  const original = metric.original ? row[metric.original] : null;
  return original !== null && differentAmounts(original, row[metric.key]) ? original : null;
}
