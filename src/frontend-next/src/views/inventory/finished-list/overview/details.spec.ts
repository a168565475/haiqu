import { mount } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';
import type { FinishedOverviewOrder, FinishedPeriodKey } from '@/types/finishedOverview';
import OrderTable from './modules/order-table.vue';
import PeriodStrip from './modules/period-strip.vue';
import ShippedSection from './modules/shipped-section.vue';
import StockSection from './modules/stock-section.vue';
import { sampleOverview } from './overview-fixture';
import { buildPeriodTiles, dispatchGroups, overviewOutboundQuery } from './use-finished-overview';

function dispatch(period: FinishedPeriodKey, orders: FinishedOverviewOrder[]) {
  return mount(OrderTable, {
    props: { period, today: sampleOverview().as_of, orders, canOutbound: true, canEditLegacy: true }
  });
}

describe('按单找货', () => {
  it('方向键在五个时段间循环移动焦点，激活后才切换', async () => {
    const view = mount(PeriodStrip, {
      props: { periods: buildPeriodTiles(sampleOverview()), modelValue: 'week' },
      attachTo: document.body
    });
    try {
      const buttons = view.findAll('button');
      buttons[0].element.focus();
      await buttons[0].trigger('keydown', { key: 'ArrowLeft' });
      expect(document.activeElement).toBe(buttons[4].element);
      expect(view.emitted('update:modelValue')).toBeUndefined();
      await buttons[4].trigger('click');
      expect(view.emitted('update:modelValue')).toEqual([['undated']]);
    } finally {
      view.unmount();
    }
  });

  it('同日只显示一次日期，按还要出合计，保留跨年日期、缺品名和零库存', async () => {
    const { as_of: today, orders } = sampleOverview();
    const first = { ...orders[1], ship_date: today };
    const second = { ...orders[3], ship_date: today, period: 'week' as const, products: '', note: '单独确认' };
    const view = dispatch('week', [first, second, orders[2]]);
    const dates = view.findAll('.date');
    expect(dates).toHaveLength(2);
    expect(dates[0].text().replace(/\s/g, '')).toContain('今天12/302张1,200件');
    expect(dates[1].get('time').attributes('datetime')).toBe('2038-01-02');
    expect(dates[1].text()).toContain('2038 年');
    const row = view.findAll('.item')[1];
    expect(row.get('.name').text()).toContain('—');
    expect(row.get('.places.is-empty').text()).toBe('—');
    expect(row.get('.shortage').text()).toContain('400');
    expect(row.find('.outbound').exists()).toBe(false);
    await row.get('button.order-row').trigger('click');
    expect(row.get('.detail-row').text()).toContain('当前没有在库批次');
    expect(row.get('.detail-row').text()).toContain('单独确认');
    view.unmount();
  });

  it('同层多色、相同库位只计一个位置，实际在库不能抵掉别的颜色还差的数', async () => {
    const row = sampleOverview().orders[1];
    const places = [
      ...row.places,
      { ...row.places[0], color: '试验红', quantity: 300 },
      { ...row.places[0], location: 'TEST-B3', quantity: 70 }
    ];
    const view = dispatch('week', [{ ...row, stock: 970, extra: 370, places }]);
    const line = view.get('.order-row');
    expect(line.find('.places.is-empty').exists()).toBe(false);
    expect(line.get('.history').text().replace(/\s/g, '')).toBe('订了1,000已出200能出600');
    expect(line.findAll('.amount').map(item => item.text().replace(/\s/g, ''))).toEqual([
      '还要出800',
      '在库970',
      '还差200'
    ]);
    const floors = line.findAll('.floor');
    expect(floors[0].text().replace(/\s/g, '')).toBe('一楼7702个库位');
    expect(floors[1].text().replace(/\s/g, '')).toBe('四楼200');
    await line.trigger('click');
    expect(view.findAll('tbody tr')).toHaveLength(4);
    expect(view.get('tbody').text()).toContain('TEST-B3');
    expect(view.get('tbody').text()).toContain('试验红');
    await line.trigger('click');
    expect(line.attributes('aria-expanded')).toBe('false');
    view.unmount();
  });

  it('过了日期、没定日期的都分清货够与还差，单号不重不漏，不从订单数重算缺口', () => {
    const data = sampleOverview();
    const late = data.orders[0];
    const ready = { ...late, key: 'T9100', number: 'T9100', need: 500, ready: 500, short: 0 };
    data.orders.push(ready);
    data.periods[0] = { key: 'late', orders: 2, need: 1400, ready: 1000, short: 400 };
    expect(buildPeriodTiles(data)[0]).toMatchObject({ orders: 2, shortOrders: 1, short: 400 });
    const view = dispatch('late', [ready, late]);
    const groups = view.findAll('.order-group');
    expect(groups).toHaveLength(2);
    expect(groups[0].get('h3').text()).toContain('还差货');
    expect(groups[0].get('.name').text()).toContain(late.number);
    expect(groups[1].get('h3').text()).toContain('货够了');
    expect(groups[1].get('.name').text()).toContain(ready.number);
    expect(groups[1].find('.shortage').exists()).toBe(false);
    expect(view.findAll('.order-row')).toHaveLength(2);
    const undated = [ready, late].map(row => ({ ...row, period: 'undated' as const, ship_date: null }));
    expect(dispatchGroups('undated', undated).map(group => group.count)).toEqual([1, 1]);
    view.unmount();
  });

  it('任务单全是旧货时只带入库批次，混有挂任务款的库存时只带任务单号', () => {
    const task = sampleOverview().orders[1];
    const oldOnly = { ...task, receipt_ids: ['old-a', 'old-b'] };
    const mixed = { ...task, receipt_ids: [] };
    expect(overviewOutboundQuery(oldOnly)).toEqual({ receipt_ids: 'old-a,old-b' });
    expect(overviewOutboundQuery(mixed)).toEqual({ production_task_id: 'task-1' });
  });

  it('保留大单完整千分位数字，旧单带齐所有批次，没批次也没任务单就不能出库', () => {
    const [legacy] = sampleOverview().orders;
    expect(overviewOutboundQuery(legacy)).toEqual({ receipt_ids: 'rec-1,rec-2' });
    const row = {
      ...legacy,
      products: '测试长品名'.repeat(4),
      ordered: 530100,
      need: 530000,
      short: 529500,
      receipt_ids: []
    };
    const view = dispatch('late', [row]);
    expect(view.get('.name').text()).toContain(row.products);
    expect(view.get('.history').text()).toContain('530,100');
    expect(view.get('.shortage').text()).toContain('529,500');
    expect(view.find('.outbound').exists()).toBe(false);
    expect(view.get('.ops').text()).toBe('改日期');
    view.unmount();
  });
});

describe('库存和出库', () => {
  it('按在库总量显示 90 天占比，五档、各楼层和长品名均可读，四种原因和全部单可展开', async () => {
    const { stock, old_stock: oldStock } = sampleOverview();
    oldStock[0].products = '测试品甲、测试品乙、'.repeat(8);
    oldStock[3].reason = 'closed';
    const view = mount(StockSection, { props: { stock, oldStock } });
    expect(view.get('.older').text()).toContain('64%');
    expect(view.get('.older').text()).toContain('3,200 件');
    expect(view.findAll('dd').map(cell => cell.text())).toEqual(['1,000', '800', '700', '1,500', '1,000']);
    expect(view.get('.zones').text().replace(/\s/g, '')).toBe('一楼3,000四楼2,000');
    const old = view.get('section[aria-label="压得最多的"]');
    expect(old.findAll('li')).toHaveLength(10);
    expect(old.text()).toContain(oldStock[0].products);
    expect(old.text()).toContain('订单出够了');
    expect(old.text()).toContain('不知道订单数');
    expect(old.text()).toContain('订单还要');
    expect(old.findAll('li')[3].text()).toContain('不再出了');
    await old.get('header button').trigger('click');
    expect(old.findAll('li')).toHaveLength(12);
    await old.get('header button').trigger('click');
    expect(old.findAll('li')).toHaveLength(10);
    view.unmount();
  });

  it('月图显示零值及月份，部分出库和最近出库独立展开，末项能打开出库单', async () => {
    const shipped = sampleOverview().shipped!;
    const view = mount(ShippedSection, { props: { shipped } });
    expect(view.get('header').text().replace(/\s/g, '')).toBe('已出库今天100这周700这个月3,000');
    const months = view.findAll('figure li');
    expect(months).toHaveLength(12);
    expect(months[0].get('b').text()).toBe('0');
    expect(months[11].get('time').text()).toBe('2037-12');
    expect(months[11].get('b').text()).toBe('3,000');
    const partial = view.get('[aria-label="出了一部分的"]');
    const recent = view.get('[aria-label="最近出库"]');
    expect(partial.findAll('li')).toHaveLength(10);
    await partial.get('header button').trigger('click');
    expect(partial.findAll('li')).toHaveLength(11);
    expect(recent.findAll('li')).toHaveLength(10);
    await recent.get('header button').trigger('click');
    expect(recent.findAll('li')).toHaveLength(12);
    await recent.get('li:last-child button').trigger('click');
    expect(view.emitted('openOutbound')).toEqual([['out-11']]);
    view.unmount();
  });
});
