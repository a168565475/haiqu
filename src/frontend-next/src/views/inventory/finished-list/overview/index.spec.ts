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

const periodBtn = (label: string) => wrapper.findAll('.periods button').find(btn => btn.text().includes(label))!;
const summary = () => wrapper.get('.summary').text().replace(/\s/g, '');
const saveButton = () => wrapper.findAll('[role="dialog"] button').find(btn => btn.text() === '保存')!;

describe('成品概况页', () => {
  it('加载中仍保留页签和页头操作，不把未返回的数量当作零', async () => {
    api.overview.mockReturnValueOnce(new Promise(vi.fn()));
    await render();
    expect(wrapper.find('[aria-busy="true"]').exists()).toBe(true);
    expect(wrapper.get('.overview-header button').text()).toBe('成品入库');
    expect(wrapper.get('.overview-header nav').text()).toBe('库存汇总');
    expect(wrapper.find('.summary').exists()).toBe(false);
  });

  it('默认这周，五段数量和截止日常显，切换后汇总、明细和空态同步变化', async () => {
    await render();
    expect(summary()).toContain('这周要出1,300件货够了1张还差货1张在库能出1,100还差200');
    expect(summary()).toContain('在库5,000件3,200件放了90天以上');
    expect(wrapper.findAll('.periods button')).toHaveLength(5);
    expect(periodBtn('过了日期').text().replace(/\s/g, '')).toContain('过了日期1张还差货1张');
    expect(periodBtn('这周').attributes('aria-pressed')).toBe('true');
    expect(periodBtn('这周').text()).toContain('到 1/3');
    expect(periodBtn('下周').text()).toContain('到 1/10');
    expect(wrapper.findAll('.order-row')).toHaveLength(2);

    await periodBtn('过了日期').trigger('click');
    expect(periodBtn('过了日期').attributes('aria-pressed')).toBe('true');
    expect(summary()).toContain('在库能出500还差400');
    expect(wrapper.findAll('.order-row')).toHaveLength(1);
    expect(wrapper.get('.order-row').text()).toContain('T8999');
    expect(periodBtn('这周').text().replace(/\s/g, '')).toContain('1,300件能出1,100差200');

    await periodBtn('下周').trigger('click');
    expect(wrapper.findAll('.order-row')).toHaveLength(0);
    expect(wrapper.text()).toContain('这段时间没有要出的货');
  });

  it('点单号展开楼层、库位、品名、颜色、数量和备注，换时段后收起', async () => {
    await render();
    const [first, second] = wrapper.findAll('button.order-row');
    expect(first.findAll('.floor').map(floor => floor.text().replace(/\s/g, ''))).toEqual([
      '一楼400TEST-A2',
      '四楼200'
    ]);
    expect(wrapper.find('.detail-row').exists()).toBe(false);
    await first.trigger('click');
    expect(first.attributes('aria-expanded')).toBe('true');
    const cells = wrapper.findAll('.detail-row td').map(cell => cell.text());
    expect(cells).toEqual(['一楼 TEST-A2', '测试款乙', '试验蓝', '400', '四楼', '测试款乙', '试验灰', '200']);
    expect(wrapper.text()).not.toContain('未分库位');
    await second.trigger('click');
    expect(wrapper.text()).toContain('先发这一批');
    await periodBtn('没定日期').trigger('click');
    await periodBtn('这周').trigger('click');
    expect(wrapper.find('.detail-row').exists()).toBe(false);
  });

  it('权限隐藏：无出库/改日期/出库记录权限时隐藏对应按钮和整块区域', async () => {
    auth.hasPermission.mockReturnValue(false);
    api.overview.mockResolvedValue(sampleOverview({ shipped: null }));
    await render();

    expect(wrapper.text()).not.toContain('改日期');
    expect(wrapper.findAll('.ops button')).toHaveLength(0);
    expect(wrapper.find('section[aria-label="已出库"]').exists()).toBe(false);

    // 有出库权限但库存为 0 的单不显示出库按钮
    wrapper.unmount();
    auth.hasPermission.mockImplementation((code: string) => code === 'inventory.add_finishedgoodsoutbound');
    api.overview.mockResolvedValue(sampleOverview());
    await render();
    expect(wrapper.text()).not.toContain('改日期');
    expect(wrapper.findAll('.outbound')).toHaveLength(2);
    await periodBtn('以后').trigger('click');
    expect(wrapper.findAll('.ops button')).toHaveLength(0);
  });

  it('点出库按任务单和旧单分别带参数跳转，点最近出库跳出库单详情', async () => {
    await render();
    const rows = wrapper.findAll('.plan .item');
    await rows[0].get('.outbound').trigger('click');
    expect(router.push).toHaveBeenCalledWith({
      name: 'finished-goods-outbound-new',
      query: { production_task_id: 'task-1' }
    });

    await rows[1].get('.outbound').trigger('click');
    expect(router.push).toHaveBeenCalledWith({
      name: 'finished-goods-outbound-new',
      query: { receipt_ids: 'rec-9' }
    });

    expect(wrapper.find('.detail-row').exists()).toBe(false);
    await wrapper.get('section[aria-label="已出库"] button.recent').trigger('click');
    expect(router.push).toHaveBeenCalledWith({
      name: 'finished-goods-outbound-detail',
      params: { outboundId: 'out-0' }
    });
  });

  it('改日期：读取旧单带 ETag 保存并刷新；412 冲突提示重新打开', async () => {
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

    // 第一行是任务单，没有改日期；第二行是旧单，有改日期
    const rows = wrapper.findAll('.plan .item');
    expect(rows[0]!.text()).not.toContain('改日期');
    expect(rows[1]!.get('.ops button:last-child').text()).toBe('改日期');
    await rows[1]!.get('.ops button:last-child').trigger('click');
    await flushPromises();

    expect(api.getLegacy).toHaveBeenCalledWith('legacy-2');
    const dialog = wrapper.get('[role="dialog"]');
    await dialog.get('input[inputmode="numeric"]').setValue('600');
    await dialog.get('input[type="checkbox"]').setValue(true);
    await saveButton().trigger('click');
    await flushPromises();

    expect(api.patchLegacy).toHaveBeenCalledWith(
      'legacy-2',
      { ship_date: '2038-01-02', order_quantity: 600, closed: true },
      '"v1"'
    );
    expect(api.overview).toHaveBeenCalledTimes(2);

    // 412 并发冲突
    const conflict = new AxiosError('precondition failed');
    conflict.response = { status: 412, data: {} } as never;
    api.patchLegacy.mockRejectedValueOnce(conflict);
    await rows[1]!.get('.ops button:last-child').trigger('click');
    await flushPromises();
    const reopened = wrapper.get('[role="dialog"]');
    await saveButton().trigger('click');
    await flushPromises();
    expect(reopened.text()).toContain('已被别人修改');
    expect(saveButton().attributes('disabled')).toBeDefined();
  });

  it('接口失败支持重试，完全无库存有空态', async () => {
    api.overview.mockRejectedValueOnce(new Error('boom')).mockResolvedValueOnce(sampleOverview());
    await render();
    expect(wrapper.text()).toContain('成品概况加载失败');
    await wrapper.get('[role="alert"] button').trigger('click');
    await flushPromises();

    expect(wrapper.find('[role="alert"]').exists()).toBe(false);
    expect(wrapper.findAll('.order-row')).toHaveLength(2);

    wrapper.unmount();
    api.overview.mockResolvedValue(
      sampleOverview({
        stock: { total: 0, orders: 0, old: 0, extra: 0, unknown: 0, ages: [], places: [] },
        periods: [
          { key: 'late', orders: 0, need: 0, ready: 0, short: 0 },
          { key: 'week', orders: 0, need: 0, ready: 0, short: 0 }
        ],
        orders: [],
        old_stock: []
      })
    );
    await render();
    expect(wrapper.get('.summary').text()).toContain('这周没有要出的货');
    expect(wrapper.get('.summary').text()).toContain('现在没有在库成品');
    expect(wrapper.text()).toContain('没有放了 90 天以上的库存');
  });
});
