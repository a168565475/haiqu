/**
 * 手填金额转成两位小数文本：全程按文字处理，不转成浮点数。
 * 多出的小数四舍五入到分；不是数字时返回空文本。
 */
export function centText(input: string): string {
  const matched = /^([+-]?)(\d*)(?:\.(\d*))?$/.exec(input.trim());
  if (!matched || !(matched[2] || matched[3])) return '';
  const [, sign, whole, fraction = ''] = matched;
  const cents = BigInt(`${whole || '0'}${fraction.slice(0, 2).padEnd(2, '0')}`) + (fraction[2] >= '5' ? 1n : 0n);
  const text = cents.toString().padStart(3, '0');
  return `${sign === '-' && cents ? '-' : ''}${text.slice(0, -2)}.${text.slice(-2)}`;
}
