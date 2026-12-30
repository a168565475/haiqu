import { mount } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';
import type { FinishedOverviewOrder, FinishedPeriodKey } from '@/types/finishedOverview';
import { boardDay, groupOrders, stockBands, summarizeZones } from './board';
import type { BoardColumn } from './board';
import OrderCard from './modules/order-card.vue';
import OrderColumn from './modules/order-column.vue';
import OverviewPanels from './modules/overview-panels.vue';
import { sampleOverview } from './overview-fixture';
import { overviewOutboundQuery } from './use-finished-overview';

const sample = sampleOverview();
const [legacy, task, full, future] = sample.orders;

function order(
  key: string,
  period: FinishedPeriodKey,
  need: number,
  date: string | null,
  ready = 0
): FinishedOverviewOrder {
  return {
    ...future,
    key,
    number: key,
    period,
    need,
    ordered: need,
    ready,
    stock: ready,
    short: need - ready,
    ship_date: date
  };
}

describe('概况分组', () => {
  it('每张只落一处，按各栏规则排列，不改变接口的顺序和数量', () => {
    const rows = [
      order('T9101', 'late', 500, '2037-12-01', 500),
      order('T9102', 'later', 80, '2038-02-08', 20),
      order('T9103', 'week', 70, '2037-12-31', 50),
      order('T9104', 'late', 900, '2037-12-10', 600),
      order('T9105', 'week', 200, '2038-01-02'),
      order('T9106', 'week', 100, '2037-12-30'),
      order('T9107', 'week', 150, '2037-12-30'),
      order('T9108', 'late', 200, '2037-11-20'),
      order('T9109', 'late', 300, '2037-11-30'),
      order('T9110', 'undated', 900, null),
      order('T9111', 'later', 60, '2038-01-20'),
      order('T9112', 'next_week', 30, '2038-01-04'),
      { ...legacy, key: 'T9113', leftover: true },
      { ...legacy, key: 'T9114', leftover: true, ready: 600, period: 'undated' as const, ship_date: null }
    ];
    const before = structuredClone(rows);
    const groups = groupOrders(rows);
    const keys = Object.values(groups)
      .flat()
      .map(row => row.key);
    expect(keys.sort()).toEqual(rows.map(row => row.key).sort());
    expect(new Set(keys).size).toBe(rows.length);
    expect(groups.ready.map(row => row.key)).toEqual(['T9103', 'T9102', 'T9104', 'T9101']);
    expect(groups.week.map(row => row.key)).toEqual(['T9107', 'T9106', 'T9105']);
    expect(groups.late.map(row => row.key)).toEqual(['T9109', 'T9108']);
    expect(groups.later.map(row => row.key)).toEqual(['T9112', 'T9111', 'T9110']);
    expect(groups.leftover.map(row => row.key)).toEqual(['T9114', 'T9113']);
    expect(rows).toEqual(before);
  });

  it('楼层先四楼、一楼，其他照实保留，同一层不同库位颜色相加', () => {
    const places = [
      ...task.places,
      { ...task.places[0], zone: '楼层待查', quantity: 15 },
      { ...task.places[0], color: '试验红', location: 'TEST-B3', quantity: 70 }
    ];
    expect(summarizeZones(places)).toEqual([
      { zone: '四楼', quantity: 200 },
      { zone: '一楼', quantity: 470 },
      { zone: '楼层待查', quantity: 15 }
    ]);
    const view = mount(OrderCard, {
      props: { order: { ...task, places, stock: 685 }, today: sample.as_of, canOutbound: true }
    });
    expect(view.get('.card-caption').text().replace(/\s/g, '')).toContain('还差200件');
    expect(view.get('.card-amount b').text()).toBe('600');
    expect(view.text()).not.toContain('TEST-B3');
    expect(view.text()).not.toContain('试验红');
    view.unmount();
  });

  it('日期使用接口当天，跨年和无日期分别显示', () => {
    expect(boardDay(sample.as_of, sample.as_of, '要出')).toBe('今天要出');
    expect(boardDay('2038-01-02', sample.as_of, '要出')).toBe('1月2日要出');
    expect(boardDay('2037-12-20', sample.as_of, '该出')).toBe('12月20日该出');
    expect(boardDay(sample.as_of, sample.as_of, '出的')).toBe('今天出的');
    expect(boardDay(null, sample.as_of, '要出')).toBe('没定出货日');
  });

  it('出库优先使用全部旧货批次，混有任务库存时用任务，无参数则不出库', () => {
    expect(overviewOutboundQuery({ ...task, receipt_ids: ['old-a', 'old-b'] })).toEqual({ receipt_ids: 'old-a,old-b' });
    expect(overviewOutboundQuery(task)).toEqual({ production_task_id: 'task-1' });
    expect(overviewOutboundQuery(legacy)).toEqual({ receipt_ids: 'rec-1,rec-2' });
    expect(overviewOutboundQuery({ ...legacy, receipt_ids: [] })).toBeNull();
    const view = mount(OrderCard, {
      props: { order: { ...legacy, receipt_ids: [] }, today: sample.as_of, canOutbound: true }
    });
    expect(view.find('.card-outbound').exists()).toBe(false);
    view.unmount();
  });
});

describe('三栏看板', () => {
  it.each([
    ['ready', 5],
    ['week', 8],
    ['late', 8]
  ] as const)('%s 原地展开和收起，后续订单在这周栏单独展开', async (kind: BoardColumn, limit: number) => {
    const orders = Array.from({ length: limit + 2 }, (_, index) => ({
      ...(kind === 'ready' ? full : future),
      period: kind === 'late' ? ('late' as const) : ('week' as const),
      key: `T92${index}`
    }));
    const view = mount(OrderColumn, {
      props: { kind, orders, later: kind === 'week' ? [future] : undefined, today: sample.as_of, canOutbound: true }
    });
    expect(view.findAll('.order-card')).toHaveLength(limit);
    const toggle = view.get('.column-more');
    expect(toggle.text()).toBe('还有 2 单');
    await toggle.trigger('click');
    expect(toggle.attributes('aria-expanded')).toBe('true');
    expect(view.findAll('.order-card')).toHaveLength(orders.length);
    if (kind === 'week') {
      const later = view.get('.column-later');
      expect(later.text()).toBe('以后要出，共 1 单');
      await later.trigger('click');
      expect(view.get('.later-cards').text()).toContain(future.number);
      expect(view.findAll('.order-card')).toHaveLength(orders.length + 1);
      await later.trigger('click');
      expect(view.find('.later-cards').exists()).toBe(false);
    }
    await toggle.trigger('click');
    expect(view.findAll('.order-card')).toHaveLength(limit);
    expect(toggle.attributes('aria-expanded')).toBe('false');
    view.unmount();
  });

  it('没货显示完整需求和日期，没有品名只显示一次单号', async () => {
    const row = { ...future, products: '', need: 530000, ship_date: sample.as_of };
    const view = mount(OrderCard, { props: { order: row, today: sample.as_of, canOutbound: true } });
    expect(view.get('.card-name').text()).toBe(row.number);
    expect(view.text().split(row.number)).toHaveLength(2);
    expect(view.get('.card-amount b').text()).toBe('530,000');
    expect(view.get('.card-amount').text().replace(/\s/g, '')).toBe('缺530,000件');
    expect(view.text()).toContain('今天要出');
    expect(view.find('.card-outbound').exists()).toBe(false);
    expect(view.get('button').attributes('type')).toBe('button');
    await view.get('.card-name').trigger('click');
    expect(view.emitted('detail')).toEqual([[row]]);
    view.unmount();
  });
});

describe('库存和已出库', () => {
  it('按档位键归并三段，楼层排序，库存和最近出库各六行，旧单入口和出库单均可打开', async () => {
    const data = sampleOverview();
    data.stock.ages.reverse();
    data.old_stock[0].products = '测试品甲、测试品乙';
    expect(stockBands(data.stock).map(band => band.quantity)).toEqual([1800, 2200, 1000]);
    const view = mount(OverviewPanels, { props: { data, leftoverCount: 7 } });
    expect(view.get('.stock-total').text().replace(/\s/g, '')).toBe('共5,000件');
    expect(view.findAll('.stock-legend dd').map(cell => cell.text())).toEqual(['1,800件', '2,200件', '1,000件']);
    expect(view.get('.stock-floors').text().replace(/\s/g, '')).toBe('四楼2,000件一楼3,000件');
    const stock = view.get('[aria-label="库存"]');
    expect(stock.findAll('.panel-row')).toHaveLength(6);
    expect(stock.get('.panel-product').text()).toContain('测试品甲 等');
    expect(stock.get('.panel-number').text()).toBe('300件');
    expect(stock.get('.panel-when').text()).toBe('放了 400 天');
    expect(stock.get('.old-entry').text()).toContain('做完没出的旧单，共 7 单');
    await stock.get('button').trigger('click');
    expect(view.emitted('openOld')).toHaveLength(1);
    const shipped = view.get('[aria-label="已出库"]');
    expect(shipped.get('dl').text().replace(/\s/g, '')).toBe('今天100件这周700件这个月3,000件');
    expect(shipped.get('.panel-number').text()).toBe('96件');
    expect(shipped.get('.panel-when').text()).toBe('12月29日出的');
    expect(shipped.findAll('button.panel-row')).toHaveLength(6);
    await shipped.findAll('button.panel-row')[5].trigger('click');
    expect(view.emitted('openOutbound')).toEqual([['out-5']]);
    view.unmount();
  });

  it('跨年仍按实际月份，按峰值定柱高，本月加深，零出库月份也能查数', () => {
    const data = sampleOverview({ as_of: '2038-01-04' });
    data.shipped!.months.shift();
    data.shipped!.months.push({ month: '2038-01', quantity: 0 });
    const view = mount(OverviewPanels, { props: { data, leftoverCount: 0 } });
    const months = view.findAll('.chart-month');
    expect(months).toHaveLength(12);
    expect(months[10].get('i').attributes('style')).toContain('height: 100px');
    expect(months[10].attributes('title')).toContain('3,000 件');
    expect(months[11].get('time').text()).toBe('1月');
    expect(months[11].get('i').classes()).toContain('chart-current');
    expect(months[11].attributes('title')).toContain('0 件');
    view.unmount();
  });
});
