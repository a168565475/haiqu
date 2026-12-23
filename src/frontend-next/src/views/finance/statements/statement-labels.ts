import type { StatusTone } from '@/components/list/status-tone';
import type { FinanceStatement } from '@/types/financeStatements';

const settlement: Record<FinanceStatement['settlement_status'], { label: string; tone: StatusTone }> = {
  UNSETTLED: { label: '未结清', tone: 'waiting' },
  PARTIAL: { label: '部分结清', tone: 'active' },
  SETTLED: { label: '已结清', tone: 'done' }
};

/** 结算进度；已作废的单据不再有进度 */
export const settlementTag = (row: Pick<FinanceStatement, 'status' | 'settlement_status'>) =>
  row.status === 'VOID' ? { label: '已作废', tone: 'neutral' as const } : settlement[row.settlement_status];
