import type { ColorCount } from '@/utils/fabricPlanGroups';
import type { WageSchemeLine } from '@/types/workshopReporting';

/** 一名员工做一道工序的一条数量，提交时一条对应一行报工明细 */
export interface EntryLine {
  key: number;
  scheme_line_id: string;
  workshop_employee_id: string;
  production_line: number | null;
  quantity: string;
}

/** 表格里的一行：允许多人的工序把几名员工合并成一行 */
export interface ReportRow {
  key: string | number;
  scheme_line_id: string;
  line?: WageSchemeLine;
  colorInfo?: { colors: ColorCount[]; unit: string };
  multiple: boolean;
  entries: EntryLine[];
  employeeIds: string[];
  employees: Array<{ id: string; entries: EntryLine[] }>;
}

export const assemblyLines = [1, 2, 3];

/** 车间按北京时间算生产日期 */
export const shanghaiToday = () =>
  new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit'
  }).format(new Date());

/** 来源产品单位一致且数量齐全时按颜色合计；否则返回空，改显示方案自带的颜色 */
export function reportColorInfo(line?: WageSchemeLine) {
  const products = line?.source_products;
  if (!products?.length) return undefined;
  const [{ unit }] = products;
  if (products.some(product => product.unit !== unit || (product.quantity ?? null) === null)) return undefined;
  const colors = new Map<string, ColorCount>();
  products.forEach(product => {
    const label = product.color || '颜色未填';
    const color = colors.get(label) ?? { label, quantity: 0, fabrics: new Set<string>() };
    color.quantity += product.quantity ?? 0;
    colors.set(label, color);
  });
  return { colors: [...colors.values()], unit };
}

export function groupEntries(entries: EntryLine[]) {
  const grouped = new Map<string, EntryLine[]>();
  entries.forEach(entry => {
    const group = grouped.get(entry.scheme_line_id);
    if (group) group.push(entry);
    else grouped.set(entry.scheme_line_id, [entry]);
  });
  return grouped;
}

export function groupEmployees(entries: EntryLine[]) {
  const ids = [...new Set(entries.map(entry => entry.workshop_employee_id))];
  return ids.map(id => ({ id, entries: entries.filter(entry => entry.workshop_employee_id === id) }));
}

export function isBlankOrZeroQuantity(entry: EntryLine) {
  const value = entry.quantity.trim();
  return value === '' || Number(value) === 0;
}

export const isPositiveInteger = (entry: EntryLine) =>
  Number.isInteger(Number(entry.quantity)) && Number(entry.quantity) > 0;

export const submittedQuantity = (entries: EntryLine[]) =>
  entries.reduce((sum, entry) => sum + (Number(entry.quantity) || 0), 0);

export function quantitySummary(row: ReportRow) {
  const quantities = row.entries.map(entry => entry.quantity.trim().replace(/\.0+$/, ''));
  return quantities.some(Boolean) ? quantities.map(quantity => quantity || '0').join(' + ') : '';
}

export function productionLineSummary(row: ReportRow) {
  return row.entries.map(entry => (entry.production_line ? `${entry.production_line}线` : '—')).join(', ');
}

/** 整套计价的工序按“套”，其余按“次” */
export const countUnit = (line?: WageSchemeLine) => (line?.counting_mode === 'GROUP' ? '套' : '次');
