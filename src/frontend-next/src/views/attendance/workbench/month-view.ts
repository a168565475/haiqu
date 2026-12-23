import type { WorkbenchDayAttachment, WorkbenchDayCell, WorkbenchEmployeeRow } from '@/types/attendance';

const WEEKDAYS = ['日', '一', '二', '三', '四', '五', '六'];

export interface DayColumn {
  day: number;
  ymd: string;
  weekday: string;
  isRest: boolean;
}

export interface CornerMark {
  key: 'fine' | 'advance' | 'patch' | 'image';
  text: string;
}

export interface EventRow {
  id: string;
  emp: WorkbenchEmployeeRow;
  date: string;
  fineAmount: number;
  advanceAmount: number;
  reason: string;
  attachments: WorkbenchDayAttachment[];
}

export function monthColumns(month: string, count: number, restDates: string[]): DayColumn[] {
  const rest = new Set(restDates);
  const [year = 0, monthNumber = 1] = month.split('-').map(Number);
  return Array.from({ length: count }, (_, index) => {
    const day = index + 1;
    const ymd = `${month}-${String(day).padStart(2, '0')}`;
    const weekday = WEEKDAYS[new Date(year, monthNumber - 1, day).getDay()] ?? '';
    return { day, ymd, weekday, isRest: rest.has(ymd) };
  });
}

function isRestDay(emp: WorkbenchEmployeeRow, column: DayColumn) {
  if (emp.cells[column.ymd]?.override_status === 'REST') return true;
  return Array.isArray(emp.rest_dates) ? emp.rest_dates.includes(column.ymd) : column.isRest;
}

function cornerMarks(cell: WorkbenchDayCell): CornerMark[] {
  const { override } = cell;
  const patched =
    override &&
    (override.punch_in || override.punch_out || (override.status_override && override.status_override !== 'REST'));
  const marks: Array<CornerMark | false> = [
    (cell.fine_amount ?? 0) > 0 && { key: 'fine', text: '扣' },
    (cell.advance_amount ?? 0) > 0 && { key: 'advance', text: '支' },
    Boolean(patched) && { key: 'patch', text: '补' },
    (cell.attachment_count ?? 0) > 0 && { key: 'image', text: '图' }
  ];
  return marks.filter(mark => mark !== false);
}

function moneyNotes(cell: WorkbenchDayCell) {
  const { override } = cell;
  return [
    (cell.fine_amount ?? 0) > 0 && `当日扣款 ¥${cell.fine_amount}`,
    override?.fine_reason && `扣款事由：${override.fine_reason}`,
    (cell.advance_amount ?? 0) > 0 && `当日预支 ¥${cell.advance_amount}`,
    override?.advance_reason && `预支说明：${override.advance_reason}`,
    (cell.attachment_count ?? 0) > 0 && `凭证图片 ${cell.attachment_count} 张`
  ];
}

function dayTitle(emp: WorkbenchEmployeeRow, ymd: string, day: { isRest: boolean; canWrite: boolean }) {
  const { isRest, canWrite } = day;
  const cell = emp.cells[ymd];
  if (!cell) {
    return `${ymd} · ${emp.name}${isRest ? ' · [休息日]' : ''} · ${canWrite ? '点击处理考勤/扣款' : '暂无记录'}`;
  }
  const exceptions = cell.daily_summary?.exceptions ?? [];
  return [
    ymd,
    emp.name,
    isRest && cell.override_status !== 'REST' && '[休息日]',
    cell.label && `[${cell.label}]`,
    (cell.in_time || cell.out_time) && `上班 ${cell.in_time || '—'} / 下班 ${cell.out_time || '—'}`,
    (cell.overtime_hours ?? 0) > 0 && `加班 ${cell.overtime_hours}小时`,
    ...moneyNotes(cell),
    exceptions.length > 0 && `企微异常：${exceptions.join('、')}`,
    cell.override?.remark && `备注：${cell.override.remark}`
  ]
    .filter(Boolean)
    .join(' · ');
}

/** 月表里一个人一天的格子 */
export function dayView(emp: WorkbenchEmployeeRow, column: DayColumn, canWrite: boolean) {
  const cell = emp.cells[column.ymd];
  const isRest = isRestDay(emp, column);
  const punched = Boolean(cell?.in_time || cell?.out_time);
  const restOnly = isRest && !punched && !cell?.label;
  return {
    ymd: column.ymd,
    cell,
    isRest,
    punched,
    badge: cell?.label || (restOnly ? '休' : ''),
    badgeRest: restOnly || cell?.override_status === 'REST',
    marks: cell ? cornerMarks(cell) : [],
    title: dayTitle(emp, column.ymd, { isRest, canWrite })
  };
}

export function detailRowsOf(employees: WorkbenchEmployeeRow[]) {
  return employees.flatMap(emp =>
    Object.keys(emp.cells)
      .sort()
      .reverse()
      .flatMap(date => {
        const cell = emp.cells[date];
        return cell ? [{ id: `${emp.user_id}-${date}`, emp, date, cell }] : [];
      })
  );
}

function eventRow(emp: WorkbenchEmployeeRow, date: string, cell: WorkbenchDayCell): EventRow | null {
  const { override } = cell;
  if (!override) return null;
  const fineAmount = Number(override.fine_amount || 0);
  const advanceAmount = Number(override.advance_amount || 0);
  const reasons = [override.fine_reason, override.advance_reason, override.remark]
    .map(text => (text || '').trim())
    .filter(Boolean);
  const reason = [...new Set(reasons)].join('；');
  const attachments = override.attachments ?? [];
  if (fineAmount <= 0 && advanceAmount <= 0 && !reason && !attachments.length) return null;
  return { id: `${emp.user_id}-${date}`, emp, date, fineAmount, advanceAmount, reason, attachments };
}

/** 本月登记过的扣款、预支和事件，最近的在前 */
export function eventRowsOf(employees: WorkbenchEmployeeRow[]) {
  return employees
    .flatMap(emp => Object.entries(emp.cells).map(([date, cell]) => eventRow(emp, date, cell)))
    .filter(row => row !== null)
    .sort((a, b) => b.date.localeCompare(a.date) || a.emp.name.localeCompare(b.emp.name));
}
