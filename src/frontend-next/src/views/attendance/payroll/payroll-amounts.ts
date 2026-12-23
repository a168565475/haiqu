import type { PayrollItemRow } from '@/types/attendance';
import { formatMoney, roundMoney } from '../components/amount';

export type AmountKey =
  | 'base_salary'
  | 'piece_work_amount'
  | 'bonus_amount'
  | 'overtime_amount'
  | 'full_attendance_bonus'
  | 'attendance_deduction'
  | 'fine_amount'
  | 'social_security_amount'
  | 'income_tax_amount'
  | 'post_tax_deduction';

export interface AmountNote {
  title: string;
  lines: string[];
}

export function calcLocalGross(item: PayrollItemRow) {
  const gross =
    Number(item.base_salary || 0) +
    Number(item.piece_work_amount || 0) +
    Number(item.bonus_amount || 0) +
    Number(item.overtime_amount || 0) +
    Number(item.full_attendance_bonus || 0) -
    Number(item.attendance_deduction || 0) -
    Number(item.fine_amount || 0);
  return Math.max(0, roundMoney(gross));
}

export function calcLocalNet(item: PayrollItemRow) {
  const net =
    calcLocalGross(item) -
    Number(item.social_security_amount || 0) -
    Number(item.income_tax_amount || 0) -
    Number(item.post_tax_deduction || 0);
  return Math.max(0, roundMoney(net));
}

export function summarize(items: PayrollItemRow[]) {
  const total = (pick: (item: PayrollItemRow) => number) =>
    roundMoney(items.reduce((sum, item) => sum + pick(item), 0));
  const gross = total(item => item.gross_salary ?? calcLocalGross(item));
  const companySocial = total(item => item.social_security_company || 0);
  return {
    employee_count: items.length,
    gross_salary_total: gross,
    social_security_total: total(item => item.social_security_amount || 0),
    income_tax_total: total(item => item.income_tax_amount || 0),
    company_total_cost: roundMoney(gross + companySocial),
    net_salary_total: total(calcLocalNet)
  };
}

function deductionNote(item: PayrollItemRow): AmountNote {
  const detail = item.attendance_deduction_detail ?? {};
  const money = formatMoney;
  return {
    title: '考勤扣款明细（按人事规则自动算）',
    lines: [
      `计薪基准：${detail.basis_days ?? item.required_days} 天（日薪 ¥${money(detail.daily_rate)}）`,
      `迟到扣款：¥${money(detail.late_deduction)}（超免计 ${detail.late_minutes ?? 0} 分钟）`,
      `早退扣款：¥${money(detail.early_deduction)}（${detail.early_minutes ?? 0} 分钟）`,
      `缺卡扣款：¥${money(detail.missing_deduction)}（已补卡 ${detail.patch_count ?? 0}/${detail.free_patches_limit ?? 3} 次）`,
      `旷工扣款：¥${money(detail.absent_deduction)}（旷工 ${item.absent_days} 天）`,
      `请假扣款：¥${money(detail.leave_deduction)}（超月休 ${detail.billable_leave_days ?? 0} 天）`
    ]
  };
}

function dailyNote(title: string, rows: PayrollItemRow['attendance_deduction_detail']['daily_fines']) {
  if (!rows?.length) return null;
  const lines = rows.map(row => {
    const reason = row.reason ? `（${row.reason}）` : '';
    const images = row.attachment_count > 0 ? ` [图${row.attachment_count}]` : '';
    return `${row.date}：-¥${formatMoney(row.amount)}${reason}${images}`;
  });
  return { title, lines };
}

function taxSource(item: PayrollItemRow) {
  if (item.manual_income_tax) return '已手填覆盖';
  const enabled = item.attendance_deduction_detail?.tax_detail?.tax_enabled;
  return enabled === false ? '自动计税已关闭' : '累计预扣法自动算';
}

function taxNote(item: PayrollItemRow): AmountNote {
  const title = `个人所得税明细（${taxSource(item)}）`;
  const detail = item.attendance_deduction_detail?.tax_detail;
  if (!detail) return { title, lines: ['保存或刷新后按 2026 累计预扣法自动计算，也可按扣缴端直接手改。'] };
  return {
    title,
    lines: [
      `累计月份：${detail.months} 个月`,
      `累计应发收入：¥${formatMoney(detail.cum_gross)}`,
      `减：基本减除 ¥${formatMoney(detail.cum_standard_deduction)}`,
      `减：累计个人社保 ¥${formatMoney(detail.cum_social_security)}`,
      `减：累计专项附加 ¥${formatMoney(detail.cum_special_deduction)}`,
      `累计应纳税所得额：¥${formatMoney(detail.cum_taxable_income)}`,
      `适用税率：${Math.round(detail.tax_rate * 100)}%（速算扣除 ¥${formatMoney(detail.quick_deduction)}）`,
      `本月应扣个税：¥${formatMoney(item.income_tax_amount)}`
    ]
  };
}

/** 鼠标停在金额上时说明这个数怎么来的 */
export function amountNote(item: PayrollItemRow, key: AmountKey): AmountNote | null {
  const detail = item.attendance_deduction_detail;
  switch (key) {
    case 'attendance_deduction':
      return deductionNote(item);
    case 'fine_amount':
      return dailyNote('考勤日扣款/罚款明细（自动汇总）', detail?.daily_fines);
    case 'income_tax_amount':
      return taxNote(item);
    case 'post_tax_deduction':
      return dailyNote('本月预支明细（按应发工资正常计税，实发时扣除预支）', detail?.daily_advances);
    default:
      return null;
  }
}
