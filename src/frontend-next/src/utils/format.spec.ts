import { describe, expect, it } from 'vitest';
import { formatAmount, formatDate, formatDateTime, formatQuantity } from './format';

describe('统一格式', () => {
  it('日期按北京时间，纯日期不换算', () => {
    expect(formatDate('2026-12-22')).toBe('2026-12-22');
    expect(formatDate('2026-12-21T17:30:00Z')).toBe('2026-12-22');
    expect(formatDateTime('2026-12-21T17:30:00Z')).toBe('2026-12-22 01:30');
    expect([formatDate(null), formatDate('无效')]).toEqual(['—', '—']);
  });

  it('金额和数量加千分位且不丢精度', () => {
    expect(formatAmount('12345678901234567.8900', 'CNY')).toBe('CNY 12,345,678,901,234,567.89');
    expect(formatAmount('-1200.00', 'USD')).toBe('USD -1,200');
    expect(formatAmount('0.00', 'CNY')).toBe('CNY 0');
    expect(formatAmount(null, 'CNY')).toBe('—');
    expect(formatQuantity('1200.5000', '米')).toBe('1,200.5 米');
    expect(formatQuantity(0, '把')).toBe('0 把');
  });
});
