import { describe, expect, it } from 'vitest';
import { currentStep, guideContext } from '@/test/guide';
import { pendingSteps } from './pending-steps';
import type { PendingDialog } from './pending-steps';

const order = { task_id: 't', work_date: '2026-12-28', task_number: 'HT1', row_count: 3, can_confirm: true };
const say = (extra = {}, ...settled: string[]) =>
  currentStep(
    pendingSteps(
      { status: 'PENDING', selectedOrder: order, ...extra } as unknown as PendingDialog,
      guideContext(...settled)
    )
  ).text;

describe('教我核实打卡报工', () => {
  it('先核对数量，说过“都对”才去提交', () => {
    expect(say()).toContain('看一下「HT1」每个人报的数量');
    expect(say({}, 'checked:t:2026-12-28')).toContain('点「整单提交」');
  });

  it('数不对的，告诉他就在这里改', () => {
    const [check] = pendingSteps(
      { status: 'PENDING', selectedOrder: order } as unknown as PendingDialog,
      guideContext()
    );
    expect(check!.tip).toContain('点数量旁边的「改」');
  });

  it('换了一张单要重新核对；没单、没权限时说清楚', () => {
    expect(say({ selectedOrder: { ...order, task_id: 'other' } }, 'checked:t:2026-12-28')).toContain('看一下');
    expect(say({ selectedOrder: undefined })).toContain('没有等着核实的报工');
    expect(say({ selectedOrder: { ...order, can_confirm: false } }, 'checked:t:2026-12-28')).toContain('你不能提交');
    expect(say({ status: 'CONFIRMED' })).toContain('点「待提交」');
  });
});
