import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import ElementPlus, { ElMessage } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import FinishedOverview from './index.vue';
import { sampleOverview } from './overview-fixture';

const api = vi.hoisted(() => ({
  overview: vi.fn(),
  getLegacy: vi.fn(),
  patchLegacy: vi.fn()
}));
const auth = vi.hoisted(() => ({
  identityGeneration: 1,
  user: { is_superuser: false },
  hasPermission: vi.fn()
}));

vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));
vi.mock('@/api/finishedOverview', () => ({
  fetchFinishedOverview: api.overview,
  fetchLegacyFinishedOrder: api.getLegacy,
  updateLegacyFinishedOrder: api.patchLegacy
}));

const DialogStub = {
  props: ['modelValue', 'title'],
  template: '<section v-if="modelValue" role="dialog"><h1>{{ title }}</h1><slot /><slot name="footer" /></section>'
};

let wrapper: VueWrapper;
let router: Router;

async function render() {
  const page = { template: '<div />' };
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/inventory/finished-goods', name: 'finished-goods-inventory', component: FinishedOverview },
      { path: '/inventory/finished-goods/outbound/new', name: 'finished-goods-outbound-new', component: page },
      {
        path: '/inventory/finished-goods/outbounds/:outboundId',
        name: 'finished-goods-outbound-detail',
        component: page
      }
    ]
  });
  await router.push({ name: 'finished-goods-inventory' });
  vi.spyOn(router, 'push');
  wrapper = mount(FinishedOverview, {
    slots: { actions: '<button>成品入库</button>', tabs: '<nav>库存汇总</nav>' },
    global: {
      plugins: [ElementPlus, router],
      stubs: { AppWindowDialog: DialogStub }
    }
  });
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  auth.user = { is_superuser: false };
  auth.hasPermission.mockReturnValue(true);
  api.overview.mockResolvedValue(sampleOverview());
  vi.spyOn(ElMessage, 'success').mockReturnValue({} as never);
});

afterEach(() => {
  wrapper?.unmount();
  vi.restoreAllMocks();
});

const saveButton = () => wrapper.findAll('[role="dialog"] button').find(btn => btn.text() === '保存')!;
const readyCards = () => wrapper.findAll('.column-ready .order-card');
const detail = () => wrapper.get('.order-detail');

describe('成品概况页', () => {
  it('加载中仍保留页签和页头操作，不把未返回的数量当作零', async () => {
    api.overview.mockReturnValueOnce(new Promise(vi.fn()));
    await render();
    expect(wrapper.find('[aria-busy="true"]').exists()).toBe(true);
    expect(wrapper.get('.overview-header button').text()).toBe('成品入库');
    expect(wrapper.get('.overview-header nav').text()).toBe('库存汇总');
    expect(wrapper.find('.board-summary').exists()).toBe(false);
  });

  it('汇总和分栏来自同一批订单，能出不包含做完没出的旧单，也不包含只在库的多余数量', async () => {
    const data = sampleOverview();
    const [legacy, task, full, future] = data.orders;
    data.orders = [
      { ...task, stock: 700, extra: 100 },
      full,
      future,
      { ...legacy, leftover: true, need: legacy.ready, short: 0 },
      { ...future, period: 'week', key: 'T9201', number: 'T9201', need: 350, ship_date: data.as_of },
      { ...future, period: 'late', key: 'T9202', number: 'T9202', need: 270, ship_date: '2037-12-22' }
    ];
    api.overview.mockResolvedValue(data);
    await render();
    expect(wrapper.findAll('.summary-tile').map(tile => tile.text().replace(/\s/g, ''))).toEqual([
      '现在能出1,100件共2单',
      '这周要出，没货350件共1单',
      '过期了，没货270件共1单',
      '放了3个月以上3,200件占库存64%'
    ]);
    expect(wrapper.findAll('.board-column header b').map(node => node.text())).toEqual([
      '共 2 单',
      '共 1 单',
      '共 1 单'
    ]);
    expect(readyCards()).toHaveLength(2);
    expect(wrapper.get('.column-week .card-name').text()).toBe(future.products);
    expect(wrapper.get('.column-week .card-amount').text().replace(/\s/g, '')).toBe('缺350件');
    expect(wrapper.get('.column-week .card-caption').text()).toContain('今天要出');
    expect(wrapper.get('.column-late .card-amount b').text()).toBe('270');
    expect(wrapper.get('.column-late .card-overdue').text()).toBe('12月22日该出');
    expect(wrapper.text()).not.toContain(legacy.number);
    expect(wrapper.get('.old-entry').text()).toBe('做完没出的旧单，共 1 单');
    await wrapper.get('.old-entry').trigger('click');
    expect(wrapper.get('[role="dialog"] h1').text()).toBe('做完没出的旧单，共 1 单');
    expect(wrapper.get('[role="dialog"] .card-identity').text()).toContain(legacy.number);
    await wrapper.get('[role="dialog"] .card-detail').trigger('click');
    expect(detail().text()).toContain(legacy.number);
    expect(detail().text()).toContain('改日期');
  });

  it('七位数保留完整件数，库存占比和卡片上的单号、出货日分别显示', async () => {
    const data = sampleOverview();
    const quantity = 1234567;
    const row = {
      ...data.orders[1],
      products: '试验长品名'.repeat(6),
      ordered: quantity,
      shipped: 0,
      stock: quantity,
      ready: quantity,
      need: quantity,
      short: 0,
      ship_date: data.as_of,
      places: [{ ...data.orders[1].places[0], quantity }]
    };
    data.orders = [row];
    data.stock.old = quantity;
    data.stock.total = quantity;
    api.overview.mockResolvedValue(data);
    await render();
    const tiles = wrapper.findAll('.summary-value');
    expect(tiles[0].text().replace(/\s/g, '')).toBe('1,234,567件共1单');
    expect(tiles[3].text().replace(/\s/g, '')).toBe('1,234,567件占库存100%');
    const card = readyCards()[0];
    expect(card.get('.card-amount').text().replace(/\s/g, '')).toBe('能出1,234,567件');
    expect(card.get('.card-floor').text().replace(/\s/g, '')).toBe('一楼1,234,567件');
    expect(card.get('.card-identity').text()).toContain(row.number);
    expect(card.get('.card-identity').text()).toContain('今天要出');
  });

  it('先品名后单号，卡片只显示楼层合计，点击楼层打开库位、颜色和数量明细', async () => {
    await render();
    const [first, second, late] = readyCards();
    expect(first.get('.card-name').text()).toBe('测试款乙');
    expect(first.get('.card-identity').text()).toContain('HTT9001');
    expect(first.findAll('.card-floor').map(floor => floor.text().replace(/\s/g, ''))).toEqual([
      '四楼200件',
      '一楼400件'
    ]);
    expect(first.get('.card-amount').text().replace(/\s/g, '')).toBe('能出600件');
    expect(first.get('.card-caption').text().replace(/\s/g, '')).toContain('12月31日要出还差200件');
    expect(second.text()).toContain('全部能出');
    expect(late.get('.card-overdue').text()).toBe('12月20日该出');
    expect(wrapper.text()).not.toContain('先发这一批');
    expect(wrapper.text()).not.toContain('TEST-A2');
    expect(wrapper.text()).not.toContain('订了');
    expect(first.get('button.card-detail').attributes('aria-haspopup')).toBe('dialog');
    await first.get('.card-floor').trigger('click');
    expect(wrapper.get('[role="dialog"]').text()).toContain('订单明细');
    expect(detail().text()).toContain('出货日 2037-12-31');
    expect(detail().get('dl').text().replace(/\s/g, '')).toBe('订了1,000件已出200件在库600件还差200件');
    expect(
      detail()
        .findAll('td')
        .map(cell => cell.text())
    ).toEqual(['一楼 TEST-A2', '试验蓝', '400件', '四楼', '试验灰', '200件']);
    expect(detail().text()).not.toContain('未分库位');
    expect(detail().text()).not.toContain('改日期');
  });

  it('空栏保留，以后要出在本栏打开，没货仍能看备注和改日期', async () => {
    const data = sampleOverview();
    const future = data.orders[3];
    data.orders = [
      {
        ...future,
        period: 'undated',
        ship_date: null,
        products: '',
        task_id: null,
        legacy_id: 'legacy-5',
        note: '测试备注'
      }
    ];
    api.overview.mockResolvedValue(data);
    await render();
    expect(wrapper.findAll('.column-empty')).toHaveLength(3);
    expect(wrapper.find('.order-card').exists()).toBe(false);
    await wrapper.get('.column-week .column-later').trigger('click');
    expect(wrapper.get('.column-week .order-card').text()).toContain(future.number);
    expect(wrapper.get('.column-week .card-caption').text()).toBe('没定出货日');
    expect(wrapper.find('.card-outbound').exists()).toBe(false);
    await wrapper.get('.card-detail').trigger('click');
    expect(detail().get('h2').text()).toBe(future.number);
    expect(detail().get('.detail-identity').text()).toContain('没定出货日');
    expect(detail().text()).toContain('当前没有在库批次');
    expect(detail().text()).toContain('测试备注');
    expect(detail().text()).toContain('改日期');
  });

  it('没有权限时隐藏出库和改日期，shipped 为空时下面只剩库存', async () => {
    auth.hasPermission.mockReturnValue(false);
    api.overview.mockResolvedValue(sampleOverview({ shipped: null }));
    await render();
    expect(wrapper.find('.card-outbound').exists()).toBe(false);
    expect(wrapper.find('[aria-label="已出库"]').exists()).toBe(false);
    expect(wrapper.findAll('.board-panel')).toHaveLength(1);
    expect(wrapper.get('.board-panel').attributes('aria-label')).toBe('库存');
    await readyCards()[1].get('.card-detail').trigger('click');
    expect(detail().text()).toContain('先发这一批');
    expect(detail().text()).not.toContain('改日期');
  });

  it('出库按钮不打开明细，分别带任务单或全部批次跳转，最近出库进入对应出库单', async () => {
    await render();
    const rows = readyCards();
    await rows[0].get('.card-outbound').trigger('click');
    expect(router.push).toHaveBeenCalledWith({
      name: 'finished-goods-outbound-new',
      query: { production_task_id: 'task-1' }
    });
    await rows[2].get('.card-outbound').trigger('click');
    expect(router.push).toHaveBeenCalledWith({
      name: 'finished-goods-outbound-new',
      query: { receipt_ids: 'rec-1,rec-2' }
    });
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    await wrapper.get('[aria-label="已出库"] button.panel-row').trigger('click');
    expect(router.push).toHaveBeenCalledWith({
      name: 'finished-goods-outbound-detail',
      params: { outboundId: 'out-0' }
    });
  });

  it('旧单从明细改日期，带 ETag 保存后刷新，412 冲突禁止继续提交', async () => {
    const data = {
      id: 'legacy-2',
      order_number: 'T9002',
      order_quantity: 500,
      ship_date: '2038-01-02',
      closed: false,
      note: ''
    };
    api.getLegacy.mockResolvedValue({ data, etag: '"v1"' });
    api.patchLegacy.mockResolvedValue({ data: { ...data, order_quantity: 600, closed: true }, etag: '"v2"' });
    await render();

    async function edit() {
      await readyCards()[1].get('.card-detail').trigger('click');
      await detail().get('button').trigger('click');
      await flushPromises();
    }

    await edit();
    expect(api.getLegacy).toHaveBeenCalledWith('legacy-2');
    expect(wrapper.get('.legacy-unit').text()).toBe('件');
    await wrapper.get('input[inputmode="numeric"]').setValue('600');
    await wrapper.get('input[type="checkbox"]').setValue(true);
    await saveButton().trigger('click');
    await flushPromises();
    expect(api.patchLegacy).toHaveBeenCalledWith(
      'legacy-2',
      { ship_date: '2038-01-02', order_quantity: 600, closed: true },
      '"v1"'
    );
    expect(api.overview).toHaveBeenCalledTimes(2);
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);

    const conflict = new AxiosError('precondition failed');
    conflict.response = { status: 412, data: {} } as never;
    api.patchLegacy.mockRejectedValueOnce(conflict);
    await edit();
    await saveButton().trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('已被别人修改');
    expect(saveButton().attributes('disabled')).toBeDefined();
  });

  it('接口失败支持重试，无库存、无订单显示空栏和零占比', async () => {
    const empty = sampleOverview({
      stock: { total: 0, orders: 0, old: 0, extra: 0, unknown: 0, ages: [], places: [] },
      orders: [],
      old_stock: [],
      shipped: null
    });
    api.overview.mockRejectedValueOnce(new Error('boom')).mockResolvedValueOnce(empty);
    await render();
    expect(wrapper.text()).toContain('成品概况加载失败');
    await wrapper.get('[role="alert"] button').trigger('click');
    await flushPromises();

    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.findAll('.board-column h2').map(node => node.text())).toEqual([
      '现在能出',
      '这周要出，没货',
      '过期了，没货'
    ]);
    expect(wrapper.findAll('.board-column header b').map(node => node.text())).toEqual([
      '共 0 单',
      '共 0 单',
      '共 0 单'
    ]);
    expect(wrapper.findAll('.column-empty').map(node => node.text())).toEqual(['没有', '没有', '没有']);
    expect(wrapper.get('.board-summary').text()).toContain('占库存 0%');
    expect(wrapper.text()).not.toContain('NaN');
    expect(wrapper.find('.column-more').exists()).toBe(false);
    await wrapper.get('.old-entry').trigger('click');
    expect(wrapper.find('.old-closed').exists()).toBe(false);
  });
});

describe('不再出的旧单', () => {
  const closed = {
    legacy_id: 'legacy-1',
    key: 'T8999',
    number: 'T8999',
    products: '测试旧款甲',
    ship_date: '2037-12-20',
    ordered: 1000,
    shipped: 100,
    stock: 500
  };

  beforeEach(() => {
    const data = sampleOverview({ closed_orders: [closed], shipped: null });
    data.orders = data.orders.filter(row => row.key !== closed.key);
    api.overview.mockResolvedValue(data);
  });

  it('能出库但不能改旧单时，弹窗不显示不再出的单', async () => {
    auth.hasPermission.mockImplementation((code: string) => code === 'inventory.add_finishedgoodsoutbound');
    await render();
    expect(wrapper.find('.card-outbound').exists()).toBe(true);
    await wrapper.get('.old-entry').trigger('click');
    expect(wrapper.find('.old-closed').exists()).toBe(false);
    expect(wrapper.text()).not.toContain(closed.number);
  });

  it('做完没出的旧单为零也能找到不再出的单，改日期弹窗可恢复这张单', async () => {
    const data = {
      id: closed.legacy_id,
      order_number: closed.number,
      order_quantity: closed.ordered,
      ship_date: closed.ship_date,
      closed: true,
      note: ''
    };
    api.getLegacy.mockResolvedValue({ data, etag: '"v1"' });
    api.patchLegacy.mockResolvedValue({ data: { ...data, closed: false }, etag: '"v2"' });
    await render();
    expect(wrapper.find('.old-closed').exists()).toBe(false);
    expect(wrapper.get('.old-entry').text()).toContain('共 0 单');
    await wrapper.get('.old-entry').trigger('click');
    const toggle = wrapper.get('.old-closed summary');
    expect(toggle.text()).toBe('不再出的，共 1 单');
    await toggle.trigger('click');
    const row = wrapper.get('.old-closed-row');
    expect(row.text().replace(/\s/g, '')).toBe('测试旧款甲T8999订了1,000件已出100件在库500件改日期');
    await row.get('button').trigger('click');
    await flushPromises();
    expect(api.getLegacy).toHaveBeenCalledWith(closed.legacy_id);
    const checkbox = wrapper.get('input[type="checkbox"]');
    expect(checkbox.element).toHaveProperty('checked', true);
    await checkbox.setValue(false);
    api.overview.mockResolvedValue(sampleOverview({ shipped: null }));
    await saveButton().trigger('click');
    await flushPromises();
    expect(api.patchLegacy).toHaveBeenCalledWith(
      closed.legacy_id,
      { ship_date: closed.ship_date, order_quantity: closed.ordered, closed: false },
      '"v1"'
    );
    expect(api.overview).toHaveBeenCalledTimes(2);
    expect(wrapper.find('.old-closed').exists()).toBe(false);
    expect(wrapper.get('.column-ready').text()).toContain(closed.number);
  });
});
