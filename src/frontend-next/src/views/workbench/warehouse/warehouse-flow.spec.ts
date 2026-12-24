import { describe, expect, it } from 'vitest';
import type { WarehouseCard, WarehouseOverview, WarehouseQueue, WarehouseRow } from '@/types/warehouseWorkbench';
import { firstToHandle, handlePage, summarize, urgency, waitText } from './warehouse-flow';

const today = '2026-12-24';
const row = (kind: string, date: string | null = null): WarehouseRow => ({
  id: `${kind}-1`,
  kind,
  task_number: 'HT1',
  product: '折叠椅',
  number: 'NO-1',
  party: '',
  date,
  status: ''
});
const hidden: WarehouseCard = { available: false, count: null, breakdown: {}, preview: null };
const queues = (cards: Partial<Record<WarehouseQueue, WarehouseCard>>): WarehouseOverview['queues'] => ({
  inbound: hidden,
  purchase: hidden,
  issue: hidden,
  dispatch: hidden,
  returns: hidden,
  ...cards
});

describe('仓库待办的先后和去处', () => {
  it('约定日期过了才算晚；车间提交的只写已等几天；没填日期不猜', () => {
    const cases: Array<[WarehouseQueue, string | null, string, string]> = [
      ['purchase', '2026-11-21', 'late', '晚 33 天'],
      ['dispatch', today, 'today', '今天到期'],
      ['returns', '2026-12-30', 'normal', '12/30 到期'],
      ['returns', null, 'normal', '日期待定'],
      ['issue', '2026-12-22', 'normal', '已等 2 天'],
      ['inbound', today, 'normal', '今天提交']
    ];
    cases.forEach(([queue, date, level, text]) => {
      expect([urgency(queue, date, today), waitText(queue, date, today)]).toEqual([level, text]);
    });
  });

  it('每类单据进到能办这张单的页面', () => {
    expect(handlePage('purchase', row('purchase'))).toEqual({ name: 'purchase-inbounds', query: { q: 'NO-1' } });
    expect(handlePage('inbound', row('semi'))).toEqual({ name: 'semi-receipt-records', query: { search: 'HT1' } });
    expect(handlePage('inbound', row('finished')).query).toEqual({ tab: 'pending', q: 'HT1' });
    expect(handlePage('issue', row('task')).query).toEqual({
      production_task_id: 'task-1',
      status: 'PENDING_REVIEW'
    });
    expect(handlePage('issue', row('issue')).params).toEqual({ issueId: 'issue-1' });
    expect(handlePage('dispatch', row('tube')).query).toEqual({ action: 'dispatch' });
    expect(handlePage('returns', row('tube')).query).toEqual({ action: 'return' });
  });

  it('先办清单带上车间等得最久的单，日期早的在前；看不到的类别不计入合计', () => {
    const overview: WarehouseOverview = {
      as_of: today,
      priority: [{ ...row('purchase', '2026-12-23'), queue: 'purchase' }],
      queues: queues({
        purchase: { available: true, count: 2, breakdown: { partial: 0, overdue: 1 }, preview: null },
        issue: { available: true, count: 1, breakdown: { documents: 1 }, preview: row('task', '2026-12-20') }
      })
    };
    expect(firstToHandle(overview).map(item => item.queue)).toEqual(['issue', 'purchase']);
    expect(summarize(overview)).toEqual({ total: 3, late: 1 });
    expect(summarize({ ...overview, queues: queues({}) }).total).toBeNull();
  });
});
