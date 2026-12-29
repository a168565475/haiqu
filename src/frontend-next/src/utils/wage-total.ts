const PRICE = /^(\d{1,8})?(?:\.(\d{1,4}))?$/;
const TIMES = /^[1-9]\d{0,3}$/;

/** 单价最多四位小数，不能写成科学计数法 */
export const isUnitPrice = (value: string) => /\d/.test(value) && PRICE.test(value.trim());
export const isTimes = (value: string) => TIMES.test(value.trim());

/** 做一件的总价 = 单价 × 次数；没填全或填错时为空。按整数算，避免 0.1 × 3 变成 0.30000000000000004 */
export function wageTotal(price: string, times: string): string {
  if (!isUnitPrice(price) || !isTimes(times)) return '';
  const [, integer = '0', fraction = ''] = price.trim().match(PRICE)!;
  const total = BigInt(integer + fraction.padEnd(4, '0')) * BigInt(times.trim());
  const digits = total.toString().padStart(5, '0');
  const decimals = digits.slice(-4).replace(/0+$/, '');
  return decimals ? `${digits.slice(0, -4)}.${decimals}` : digits.slice(0, -4);
}

/** 接口给的定点数 0.0400 显示成 0.04 */
export const plainPrice = (value: string | null | undefined) =>
  value?.includes('.') ? value.replace(/\.?0+$/, '') : (value ?? '');
