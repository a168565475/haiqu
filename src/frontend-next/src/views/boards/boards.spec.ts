import { flushPromises, mount } from '@vue/test-utils';
import type { EChartsOption } from 'echarts';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { defectTrendOption, movementTrendOption } from './chart-options';
import BoardMetrics from './modules/board-metrics.vue';
import BoardOrders from './modules/board-orders.vue';
import BoardPanel from './modules/board-panel.vue';
import BoardRanking from './modules/board-ranking.vue';
import BoardRing from './modules/board-ring.vue';
import BoardShell from './modules/board-shell.vue';
import BoardTable from './modules/board-table.vue';
import type { BoardOrder } from './types';

const orders: BoardOrder[] = [
  {
    id: '1',
    number: 'TEST-001',
    productCode: 'TEST-CHAIR',
    product: '折叠椅',
    specification: '绿色',
    planned: '100 张',
    priority: '普通',
    status: '',
    processes: [
      { label: '裁剪', state: 'done', percent: 100, note: '已完成', reason: '', overdue: false },
      { label: '车缝', state: 'working', percent: 25.5, note: '12-20 已逾期', reason: '', overdue: true },
      { label: '入库', state: 'unknown', percent: null, note: '', reason: '暂无有效工价', overdue: false }
    ]
  },
  {
    id: '2',
    number: 'TEST-002',
    productCode: 'TEST-TABLE',
    product: '露营桌',
    specification: '原木色',
    planned: '80 张',
    priority: '紧急',
    status: '还没排产',
    processes: []
  }
];

afterEach(() => vi.useRealTimers());

describe('看板', () => {
  it('搜索支持编号、产品和规格，没有结果时说明', async () => {
    const wrapper = mount(BoardOrders, { props: { rows: orders } });
    const input = wrapper.get('input');
    await input.setValue('test-chair');
    expect(wrapper.text()).toContain('折叠椅');
    expect(wrapper.text()).not.toContain('露营桌');
    await input.setValue('原木色');
    expect(wrapper.text()).toContain('露营桌');
    await input.setValue('不存在的工单');
    expect(wrapper.text()).toContain('暂无匹配工单');
    await input.setValue('');
    expect(wrapper.findAll('tbody tr')).toHaveLength(2);
    wrapper.unmount();
  });

  it.each(['narrow', 'normal', 'wide'] as const)('%s 布局写明每道工序的状态，进度未知不当成 0%', layout => {
    const wrapper = mount(BoardOrders, { props: { rows: orders, layout } });
    const steps = wrapper.findAll('li');
    expect(steps.map(node => node.attributes('aria-label'))).toEqual([
      '裁剪：已完成，100%',
      '车缝：进行中，25.5%，12-20 已逾期',
      '入库：进度未知，暂无有效工价'
    ]);
    expect(steps.map(node => node.get('.step-ring').text())).toEqual(['100%', '25%', '—']);
    // 流动的光点只给第一道没做完的工序
    expect(wrapper.findAll('.is-current')).toHaveLength(1);
    expect(steps[1]!.classes()).toContain('is-current');
    expect(wrapper.text()).toContain('还没排产');
    wrapper.unmount();
  });

  it('排行按数量从高到低，占比环报出名称和占比，都不改动传入的数据', () => {
    const rows = [
      { name: '甲', value: 1 },
      { name: '乙', value: 3 }
    ];
    const ranking = mount(BoardRanking, { props: { rows, label: '排行' } });
    expect(ranking.findAll('.name').map(node => node.text())).toEqual(['乙', '甲']);
    expect(rows[0]!.name).toBe('甲');
    ranking.unmount();
    const ring = mount(BoardRing, { props: { rows, label: '分布' } });
    expect(ring.get('.ring-center').text()).toMatch(/25\.0\s*%\s*甲/);
    ring.unmount();
  });

  it('没有数据时都写明原因', () => {
    const empty = '本月暂无报工';
    const blank = [
      mount(BoardTable, { props: { columns: [{ key: 'a', label: '甲', width: '100%' }], rows: [], empty } }),
      mount(BoardRanking, { props: { rows: [], label: '排行', empty } }),
      mount(BoardRing, { props: { rows: [], label: '分布', empty } }),
      mount(BoardPanel, {
        props: { title: '报工', icon: { render: () => null }, notice: empty },
        slots: { default: '不该出现' }
      })
    ];
    blank.forEach(wrapper => {
      expect(wrapper.text()).toContain(empty);
      expect(wrapper.text()).not.toContain('不该出现');
      wrapper.unmount();
    });
  });

  it('指标的完整数值始终可读；不良数为 0 时不标红，没有数据时不写成 0', async () => {
    const wrapper = mount(BoardMetrics, { props: { items: [{ label: '今日报工数', value: 1234 }] } });
    await flushPromises();
    expect(wrapper.get('.metric-value').attributes('aria-label')).toBe('1234');
    await wrapper.setProps({ items: [{ label: '逾期工单数', value: 0, tone: 'bad' }] });
    expect(wrapper.find('.is-bad').exists()).toBe(false);
    await wrapper.setProps({ items: [{ label: '待收货单数', value: null, tone: 'warn' }] });
    expect(wrapper.get('.metric-value').text()).toBe('—');
    wrapper.unmount();
  });

  it('数量列里的文字说明和 0 不良都不标红', () => {
    const columns = [{ key: 'bad', label: '不良数', width: '100%', tone: 'bad' as const }];
    const rows = ['待检', 0, 3].map(bad => ({ bad }));
    const wrapper = mount(BoardTable, { props: { columns, rows } });
    expect(wrapper.findAll('td').map(cell => cell.classes('board-tone-bad'))).toEqual([false, false, true]);
    wrapper.unmount();
  });

  it('没有检验就没有不良率，前一日为零就没有增长率', () => {
    const rates = (option: EChartsOption) => (option.series as Array<{ data: Array<number | null> }>)[1]!.data;
    expect(
      rates(
        defectTrendOption([
          { date: '2026-12-01', checked: 0, defective: 0 },
          { date: '2026-12-02', checked: 200, defective: 3 }
        ])
      )
    ).toEqual([null, 1.5]);
    const daily = [0, 4, 6].map((count, index) => ({ date: `2026-12-0${index + 1}`, count }));
    expect(rates(movementTrendOption('入库', daily))).toEqual([null, null, 50]);
  });

  it('离开后释放时钟，恢复原页面标题', () => {
    vi.useFakeTimers();
    const originalTitle = document.title;
    const wrapper = mount(BoardShell, {
      props: { title: '产线大屏', status: { error: '' } },
      global: { stubs: { RouterLink: true } }
    });
    expect(document.title).toBe('产线大屏');
    expect(vi.getTimerCount()).toBeGreaterThan(0);
    wrapper.unmount();
    expect(vi.getTimerCount()).toBe(0);
    expect(document.title).toBe(originalTitle);
  });
});
