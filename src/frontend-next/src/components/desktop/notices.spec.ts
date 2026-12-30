import { describe, expect, it } from 'vitest';
import { noticesFor } from './notices';
import type { NoticeRow } from './notices';

const start = Date.parse('2026-12-01T01:00:00Z');
const minute = 60_000;

function row(id: string, fields: Partial<NoticeRow> = {}): NoticeRow {
  return {
    id,
    title: '生产任务资料变更',
    event_code: 'PRODUCTION_TASK_UPDATED',
    created_at: new Date(start).toISOString(),
    read_at: null,
    ...fields
  };
}

const bom = (id: string, time = 0, code = 'BOM_UPDATED') =>
  row(id, { title: '示例单据已更新', event_code: code, created_at: new Date(start + time * minute).toISOString() });

describe('桌面提醒', () => {
  it('只发一行标题和编号，回信不带客户名，铃铛里的智能体任务不暴露自拟标题', () => {
    const reply = row('a', { event_code: 'OUTREACH_CUSTOMER_REPLIED', title: '客户回信：示例客户' });
    const task = row('b', { event_code: 'ASSISTANT_TASK', title: '企业智能体：示例金额 123' });
    expect(noticesFor([reply, task], start).notices).toEqual([
      { key: 'a', text: '客户回信' },
      { key: 'b', text: '企业智能体' }
    ]);
    const text = '普通\r\n标题';
    expect(noticesFor([row('c', { title: text })], start).notices).toEqual([{ key: 'c', text: '普通标题' }]);
    const long = row('d', { title: '树'.repeat(105) });
    expect(noticesFor([long], start).notices[0]?.text).toHaveLength(100);
  });

  it.each(['WATCH', 'TASK', 'SCHEDULE'] as const)('%s 只用接口的来源名', source => {
    const item = row('a', { source, source_label: '示例来源', title: '示例客户和金额' });
    expect(noticesFor([item], start).notices).toEqual([{ key: 'a', text: '示例来源' }]);
  });

  it('一两条分开，三条起合并，隔夜回来也只弹一次', () => {
    const news = [row('a'), row('b'), row('c')];
    expect(noticesFor(news.slice(0, 2), start).notices).toHaveLength(2);
    expect(noticesFor(news, start + 12 * 3600_000).notices).toEqual([{ key: 'list', text: '有 3 条新消息' }]);
  });

  it('重复响应、刷新、重开不重弹，同一微秒的另一条不漏；已读和失效消息不弹', () => {
    const a = row('a');
    const first = noticesFor([a, a, row('b', { read_at: a.created_at }), row('c', { title: '通知已过期' })], start);
    expect(first.notices).toEqual([{ key: 'a', text: '生产任务资料变更' }]);
    const saved = JSON.parse(JSON.stringify(first.held));
    expect(noticesFor([a, row('d')], start, saved).notices).toEqual([{ key: 'd', text: '生产任务资料变更' }]);
    const older = row('e', { created_at: '2026-12-01T00:59:59.999999Z' });
    expect(noticesFor([a, older], start, saved).notices).toEqual([]);
  });

  it('三类 BOM 各等十分钟，单条还用自己的标题，普通 BOM 确认照常弹', () => {
    for (const code of ['BOM_UPDATED', 'PRODUCTION_TASK_BOMS_CONFIRMED', 'PACKAGING_BOMS_CONFIRMED']) {
      const first = noticesFor([bom('a', 0, code)], start);
      expect(first.notices).toEqual([]);
      const held = JSON.parse(JSON.stringify(first.held));
      expect(noticesFor([], start + 10 * minute - 1, held).notices).toEqual([]);
      expect(noticesFor([], start + 10 * minute, held).notices).toEqual([{ key: 'a', text: '示例单据已更新' }]);
    }
    expect(noticesFor([bom('b', 0, 'BOM_CONFIRMED')], start).notices).toHaveLength(1);
  });

  it('按最后一条重新计时，不受另一种 BOM 影响，重复查询不延长等待', () => {
    const first = noticesFor([bom('a'), bom('p', 0, 'PACKAGING_BOMS_CONFIRMED')], start);
    const later = noticesFor([bom('b', 9), bom('a')], start + 9 * minute, first.held);
    const result = noticesFor([bom('b', 9)], start + 10 * minute, later.held);
    expect(result.notices).toEqual([{ key: 'p', text: '示例单据已更新' }]);
    const done = noticesFor([], start + 19 * minute, result.held);
    expect(done.notices).toEqual([{ key: 'list', text: 'BOM资料变更 2 条' }]);
    expect(noticesFor([bom('b', 9)], start + 29 * minute, done.held).notices).toEqual([]);
    expect(noticesFor([], start + 10 * minute, first.held).notices).toHaveLength(2);
  });

  it('一直改也只等三十分钟，隔夜的 BOM 不再额外等十分钟', () => {
    const rows = [27, 18, 9, 0].map(n => bom(String(n), n));
    const pending = noticesFor(rows, start + 29 * minute);
    expect(pending.notices).toEqual([]);
    expect(noticesFor([], start + 30 * minute, pending.held).notices).toEqual([
      { key: 'list', text: 'BOM资料变更 4 条' }
    ]);
    expect(noticesFor(rows, start + 720 * minute).notices).toEqual([{ key: 'list', text: 'BOM资料变更 4 条' }]);
  });
});
