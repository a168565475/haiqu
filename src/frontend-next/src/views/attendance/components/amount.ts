/** 工资和扣款固定保留两位小数 */
export function formatMoney(value?: number | null) {
  return Number(value ?? 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export const roundMoney = (value: number) => Math.round(value * 100) / 100;
