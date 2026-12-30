import type { OrderDetail, Payment } from '@/types/businessPurchasing';

export type StepKey = 'made' | 'supplier' | 'contract' | 'signed' | 'review';
export interface Step {
  key: StepKey;
  label: string;
  /** now 是正等着办的那一步 */
  state: 'done' | 'now' | 'later';
  who: string;
  on: string | null;
  /** 正等着谁；轮到自己的由页面换成按钮 */
  waiting: string;
}

/** 一张单从建好到能付款，一步一行：谁办的、哪天、现在等谁 */
export function flowSteps(order: OrderDetail): Step[] {
  const { review, contracts, people } = order;
  // 旧合同是导进来的，前面几步早办完了，只留盖章合同这一行
  if (order.imported_from)
    return [
      {
        key: 'signed',
        label: '盖章',
        state: review.files.length ? 'done' : 'later',
        who: '',
        on: null,
        waiting: '还没传'
      }
    ];
  const latest = contracts[0];
  const buyer = people.purchaser?.name;
  const hasContract = Boolean(latest) && !order.contract_outdated;
  const signed = hasContract && ['PENDING', 'APPROVED'].includes(review.status);
  const steps = [
    { key: 'made', label: '建单', done: true, who: order.created_by, on: order.created_at, waiting: '' },
    {
      key: 'supplier',
      label: '供应商',
      done: order.steps.supplier.state === 'done',
      who: '',
      on: null,
      waiting: buyer ? `等${buyer}选` : '还没定采购是谁'
    },
    {
      key: 'contract',
      label: '合同',
      done: hasContract,
      who: latest?.created_by ?? '',
      on: latest?.created_at ?? null,
      waiting: latest ? '改过了，要重新生成' : '还没生成'
    },
    {
      key: 'signed',
      label: '盖章',
      done: signed,
      who: signed ? review.sent_by : '',
      on: signed ? review.sent_at : null,
      waiting: buyer ? `等${buyer}传盖章合同` : '等盖章合同'
    },
    {
      key: 'review',
      label: '审核',
      done: signed && review.status === 'APPROVED',
      who: review.by,
      on: review.at,
      waiting: review.reviewers.length ? `等${review.reviewers.join('、')}审核` : '还没定谁来审核'
    }
  ] as const;
  const open = ['DRAFT', 'ACTIVE'].includes(order.status);
  const now = open ? steps.findIndex(step => !step.done) : -1;
  const stateOf = (done: boolean, index: number): Step['state'] => {
    if (done) return 'done';
    return index === now ? 'now' : 'later';
  };
  return steps.map(({ done, ...step }, index) => ({ ...step, state: stateOf(done, index) }));
}

export const isLive = (payment: Payment) => !['REJECTED', 'WITHDRAWN'].includes(payment.status);
export const canApply = (order: OrderDetail) =>
  order.allowed_actions.includes('apply') && Number(order.money.available) > 0;
/** 定金只申请一次 */
export const canApplyDeposit = (order: OrderDetail) =>
  canApply(order) &&
  Number(order.deposit_amount) > 0 &&
  !order.payments.some(row => row.kind === 'DEPOSIT' && isLive(row));
