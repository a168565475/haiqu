import { cents } from './order-model';

export type PayTiming = 'ON_DELIVERY' | 'MONTHLY' | 'OTHER' | '';

/** 常用的三种比例有现成的合同写法；别的比例也能填，合同上印金额 */
const TERMS: Record<string, { percent: number; timing: PayTiming }> = {
  FULL_ON_DELIVERY: { percent: 0, timing: 'ON_DELIVERY' },
  FULL_MONTHLY: { percent: 0, timing: 'MONTHLY' },
  D20_ON_DELIVERY: { percent: 20, timing: 'ON_DELIVERY' },
  D20_MONTHLY: { percent: 20, timing: 'MONTHLY' },
  D30_ON_DELIVERY: { percent: 30, timing: 'ON_DELIVERY' },
  D30_MONTHLY: { percent: 30, timing: 'MONTHLY' }
};
export const TIMINGS: { value: PayTiming; label: string }[] = [
  { value: 'ON_DELIVERY', label: '发货前付清' },
  { value: 'MONTHLY', label: '验货后30天内付清' },
  { value: 'OTHER', label: '自己写' }
];

export interface Payment {
  timing: PayTiming;
  /** 按比例填的；直接填金额时是 null */
  percent: number | null;
  /** 直接填的金额 */
  amount: number | null;
}

export interface PaymentFields {
  payment_term: string;
  deposit_overridden: boolean;
  deposit_amount: string;
}

/** 存着的金额刚好是整数比例，就当作按比例填的，总价变了跟着变 */
function wholePercent(amount: number, total: number): number | null {
  if (!total) return null;
  const percent = Math.round((amount / total) * 100);
  return cents((total * percent) / 100) === amount ? percent : null;
}

export function readPayment(fields: PaymentFields, total: number): Payment {
  if (fields.payment_term === 'OTHER') {
    const amount = fields.deposit_amount === '' ? null : Number(fields.deposit_amount);
    return { timing: 'OTHER', percent: null, amount };
  }
  const term = TERMS[fields.payment_term];
  if (!term) return { timing: '', percent: null, amount: null };
  if (!fields.deposit_overridden) return { timing: term.timing, percent: term.percent, amount: null };
  const amount = Number(fields.deposit_amount || 0);
  const percent = wholePercent(amount, total);
  return percent === null ? { timing: term.timing, percent, amount } : { timing: term.timing, percent, amount: null };
}

export const depositOf = (payment: Payment, total: number): number =>
  payment.percent === null ? (payment.amount ?? 0) : cents((total * payment.percent) / 100);

export const percentOf = (payment: Payment, total: number): number | null => {
  if (payment.percent !== null) return payment.percent;
  return payment.amount && total ? Math.round((payment.amount / total) * 10000) / 100 : null;
};

export function writePayment(payment: Payment, total: number): PaymentFields {
  const deposit = depositOf(payment, total);
  if (payment.timing === 'OTHER') {
    return { payment_term: 'OTHER', deposit_overridden: false, deposit_amount: deposit ? deposit.toFixed(2) : '' };
  }
  if (!payment.timing || (payment.percent === null && payment.amount === null)) {
    return { payment_term: '', deposit_overridden: false, deposit_amount: '' };
  }
  const usual = Object.entries(TERMS).find(
    ([, term]) => term.timing === payment.timing && term.percent === payment.percent
  );
  if (usual)
    return { payment_term: usual[0], deposit_overridden: false, deposit_amount: deposit ? deposit.toFixed(2) : '' };
  if (!deposit) return { payment_term: `FULL_${payment.timing}`, deposit_overridden: false, deposit_amount: '' };
  return { payment_term: `D20_${payment.timing}`, deposit_overridden: true, deposit_amount: deposit.toFixed(2) };
}
