/** 全站唯一的日期、金额、数量显示规则。时间一律按北京时间显示 */
const EMPTY = '—';

const dateTimeFormat = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23'
});

function dateTimeParts(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return Object.fromEntries(dateTimeFormat.formatToParts(date).map(part => [part.type, part.value]));
}

/** 2026-12-22；纯日期原样返回，避免时区换算差一天 */
export function formatDate(value: string | null | undefined): string {
  if (!value) return EMPTY;
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
  const parts = dateTimeParts(value);
  return parts ? `${parts.year}-${parts.month}-${parts.day}` : EMPTY;
}

/** 2026-12-22 09:30 */
export function formatDateTime(value: string | null | undefined): string {
  const parts = value ? dateTimeParts(value) : null;
  return parts ? `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}` : EMPTY;
}

/** 后端以字符串返回小数，按文本加千分位，不转成浮点数，避免大额金额丢精度 */
function groupDecimal(value: string): string | null {
  const matched = value.trim().match(/^(-?)(\d+)(?:\.(\d+))?$/);
  if (!matched) return null;
  const [, sign, integer, fraction = ''] = matched;
  const decimals = fraction.replace(/0+$/, '');
  return `${sign}${integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',')}${decimals ? `.${decimals}` : ''}`;
}

/** CNY 12,345.6 */
export function formatAmount(value: string | null | undefined, currency: string): string {
  if (!value) return EMPTY;
  return `${currency} ${groupDecimal(value) ?? value}`.trim();
}

/** 1,200 把 */
export function formatQuantity(value: string | number | null | undefined, unit = ''): string {
  if (value === null || value === undefined || value === '') return EMPTY;
  return `${groupDecimal(String(value)) ?? value} ${unit}`.trim();
}
