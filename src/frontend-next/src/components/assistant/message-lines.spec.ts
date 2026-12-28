import { describe, expect, it } from 'vitest';
import { message } from './message-fixture';
import { groupMessages, headline } from './message-lines';

const watched = (values = {}) =>
  message({ source: 'WATCH', source_label: '我帮你盯的', title: 'HT90001 的喷塑回齐了', ...values });

describe('冒泡说哪一句', () => {
  it('没有新的不说；一条 ERP 通知说标题，几条只说有几条', () => {
    expect(headline([])).toBeNull();
    expect(headline([message()])?.text).toBe('HT90001 的 BOM 改了');
    const many = headline([message(), message(), message()]);
    expect(many).toEqual({ text: '有 3 条新消息' });
  });

  it('他交代过的先说，说的就是结果', () => {
    const mine = watched();
    expect(headline([message(), mine, message()])).toEqual({ text: 'HT90001 的喷塑回齐了', message: mine });
    expect(headline([watched({ source: 'SCHEDULE', title: '每日简报', conversation_id: 'c1' })])?.text).toBe(
      '每日简报好了'
    );
    expect(headline([watched({ source: 'SCHEDULE', title: '每日简报停了' })])?.text).toBe('每日简报停了');
  });
});

describe('消息怎么叠', () => {
  it('挨着的、同一天同一种 ERP 通知叠成一行；盯的、别的种类、隔天的不叠', () => {
    const rows = [
      message(),
      message(),
      message({ event_code: 'PRODUCTION_PLAN_CREATED' }),
      watched(),
      watched(),
      message(),
      message({ created_at: '2026-12-24T01:00:00Z' })
    ];
    expect(groupMessages(rows).map(group => group.rows.length)).toEqual([2, 1, 1, 1, 1, 1]);
  });
});
