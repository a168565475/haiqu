import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import { createPinia } from 'pinia';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchVersionedPurchaseGroup } from '@/api/purchaseGroups';
import { fetchPurchaseOrderReadDetail } from '@/api/purchaseOrderReadDetail';
import StatusTag from '@/components/list/status-tag.vue';
import { button } from '@/test/list-page';
import OrderDetail from './index.vue';

const state = vi.hoisted(() => ({ permissions: [] as string[], setTabTitle: vi.fn() }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { id: 'user-1', is_superuser: false },
    hasPermission: (permission: string) => state.permissions.includes(permission),
    moduleCan: (permission: string) => state.permissions.includes(permission)
  })
}));
vi.mock('@/stores/pageTabs', () => ({
  usePageTabsStore: () => ({ accountId: 'user-1', setTabTitle: state.setTabTitle })
}));
vi.mock('@/api/purchaseOrderReadDetail', () => ({ fetchPurchaseOrderReadDetail: vi.fn() }));
vi.mock('@/api/purchaseGroups', () => ({ fetchVersionedPurchaseGroup: vi.fn() }));
const fetchOrder = vi.mocked(fetchPurchaseOrderReadDetail);
const fetchGroup = vi.mocked(fetchVersionedPurchaseGroup);

const line = {
  id: 'line-1',
  line_number: 1,
  part_name: '上下脚管',
  raw_bar_length_m: '3.35',
  actual_bar_count: 808,
  source_unit_text: '米',
  actual_purchase_quantity: '2706.8000',
  unit_price: '2.5000',
  amount: '6767.0000',
  received_quantity: '2680.0000',
  accepted_quantity: '2646.5000',
  return_quantity: '33.5000',
  received_bar_count: 800,
  accepted_bar_count: 790,
  return_bar_count: 10
};
const inboundLine = {
  ...line,
  id: 'inbound-line-1',
  purchase_order_line_id: 'line-1',
  part_name_snapshot: '上下脚管',
  source_unit_text: undefined,
  source_unit_text_snapshot: '米'
};
const inbound = { id: 'inbound-1', inbound_number: 'RK01', status: 'CONFIRMED', status_display: '已确认' };
const returned = {
  id: 'return-1',
  return_number: 'TH01',
  inbound_number: 'RK01',
  status: 'COMPLETED',
  status_display: '已完成'
};
const returnLine = {
  id: 'return-line-1',
  part_name: '上下脚管',
  raw_bar_length_m: '3.35',
  quantity: '33.5000',
  unit: '米',
  return_bar_count: 10
};

interface Overrides {
  lines?: object[];
  inboundLine?: object;
  returnLine?: object;
  [key: string]: unknown;
}
function orderFixture({ inboundLine: inboundPart, returnLine: returnPart, ...overrides }: Overrides = {}) {
  return {
    id: 'order-1',
    source_type: 'PRODUCTION',
    order_number: 'CGDD261020001',
    production_task_number: 'HT26220',
    status: 'SUBMITTED',
    status_display: '已确认',
    currency_code: 'CNY',
    currency_symbol: '¥',
    total_amount: '6767.0000',
    created_at: '2026-10-20T01:00:00Z',
    supplier_summary: [],
    product_summary: [],
    lines: [line],
    inbounds: [{ ...inbound, lines: [{ ...inboundLine, ...inboundPart }] }],
    returns: [{ ...returned, lines: [{ ...returnLine, ...returnPart }] }],
    ...overrides
  } as never;
}
const batchFixture = (overrides: Overrides = {}) =>
  orderFixture({
    purchase_group_id: 'group-1',
    batch_number: 1,
    batch_type: 'NORMAL',
    status: 'PURCHASING',
    status_display: '采购中',
    ...overrides
  });
const httpError = (status: number, message?: string) => ({
  isAxiosError: true,
  response: { status, data: message ? { error: { message } } : {} }
});

let wrapper: VueWrapper;
let router: Router;
async function open(order = orderFixture()) {
  fetchOrder.mockResolvedValue(order);
  const blank = { render: () => null };
  const names = [
    'purchase-order-detail',
    'purchase-orders',
    'purchase-group-detail',
    'packaging-purchase-detail',
    'supplier-purchase-sheets'
  ];
  router = createRouter({
    history: createMemoryHistory(),
    routes: names.map(name => ({ path: `/${name}/:id?`, name, component: blank }))
  });
  await router.push('/purchase-order-detail/order-1');
  wrapper = mount(OrderDetail, { attachTo: document.body, global: { plugins: [router, ElementPlus, createPinia()] } });
  await flushPromises();
}

type Tab = 'materials' | 'inbounds' | 'returns';
async function show(tab: Tab) {
  await wrapper.get(`#tab-${tab}`).trigger('click');
  await flushPromises();
}
const table = (tab: Tab) => wrapper.get(`[data-testid="detail-table-${tab}"]`);
function cells(tab: Tab, labels: string[], row = 0, part = '.el-table__body tbody tr') {
  const headers = table(tab)
    .findAll('thead th')
    .map(cell => cell.text());
  const values = table(tab).findAll(part)[row].findAll('td');
  return labels.map(label => values[headers.indexOf(label)].text());
}
const totals = (labels: string[]) => cells('materials', labels, 0, 'tfoot tr');
const receipts = ['累计到货', '合格入库', '退货数量'];
const inboundReceipts = ['到货数量', '合格入库', '退货数量'];
const status = () => wrapper.get('header').findComponent(StatusTag).props();
const location = () => {
  const { name, params, query } = router.currentRoute.value;
  return { name, params, query };
};

beforeEach(() => {
  vi.resetAllMocks();
  state.permissions = ['procurement.view_purchaseorder', 'procurement.view_supplierpurchasesheet'];
  fetchGroup.mockResolvedValue({ data: { group_number: 'CGZD-1' }, etag: 'v1' } as never);
});
afterEach(() => wrapper.unmount());

describe('采购数量按采购单位', () => {
  it.each([
    { kind: '旧管材', catalog: {} },
    { kind: '新目录管材', catalog: { material_catalog_id: 'catalog-1' } }
  ])('$kind的采购和收退合计均用采购米数，金额和米单价保持原计价口径', async ({ catalog }) => {
    await open(orderFixture({ lines: [{ ...line, ...catalog }], inboundLine: catalog, returnLine: catalog }));
    const purchase = ['采购数量', '单价（元）', '金额（元）'];
    expect(cells('materials', purchase)).toEqual(['2,706.8 米', '2.5 元/米', '6,767.00']);
    expect(cells('materials', receipts)).toEqual(['2,680 米', '2,646.5 米', '33.5 米']);
    expect(totals(['采购数量', '金额（元）', ...receipts])).toEqual([
      '2,706.8 米',
      '6,767.00',
      '2,680 米',
      '2,646.5 米',
      '33.5 米'
    ]);
    await show('inbounds');
    expect(cells('inbounds', inboundReceipts)).toEqual(['2,680 米', '2,646.5 米', '33.5 米']);
    await show('returns');
    expect(cells('returns', ['退货数量'])).toEqual(['33.5 米']);
  });

  it('KG 管材使用重量字段显示到货、入库和合计，忽略不同值的米数字段', async () => {
    const weights = { received_weight_kg: '250.5000', accepted_weight_kg: '240.2500', return_weight_kg: '10.2500' };
    await open(
      orderFixture({
        total_amount: '750.0000',
        lines: [
          { ...line, source_unit_text: 'KG', actual_purchase_weight_kg: '300.0000', amount: '750.0000', ...weights }
        ],
        inboundLine: { source_unit_text_snapshot: 'KG', ...weights },
        returnLine: { quantity: '10.2500', unit: 'KG' }
      })
    );
    const labels = ['采购数量', '单价（元）', '金额（元）', ...receipts];
    expect(cells('materials', labels)).toEqual(['300 kg', '2.5 元/kg', '750.00', '250.5 kg', '240.25 kg', '10.25 kg']);
    expect(totals(['采购数量', ...receipts])).toEqual(['300 kg', '250.5 kg', '240.25 kg', '10.25 kg']);
    await show('inbounds');
    expect(cells('inbounds', inboundReceipts)).toEqual(['250.5 kg', '240.25 kg', '10.25 kg']);
    await show('returns');
    expect(cells('returns', ['退货数量'])).toEqual(['10.25 kg']);
  });

  it('按根点收的批次保留公斤采购量，到货、合格和退货用实点根数合计', async () => {
    await open(
      orderFixture({
        lines: [{ ...line, receipt_quantity_mode: 'ROOTS', source_unit_text: 'KG', actual_purchase_weight_kg: '300' }],
        inboundLine: {
          source_unit_text_snapshot: 'KG',
          calculation_snapshot: { receipt_quantity_mode: 'ROOTS' }
        }
      })
    );
    const expected = ['300 kg', '800 根', '790 根', '10 根'];
    expect(cells('materials', ['采购数量', ...receipts])).toEqual(expected);
    expect(totals(['采购数量', ...receipts])).toEqual(expected);
    await show('inbounds');
    expect(cells('inbounds', inboundReceipts)).toEqual(['800 根', '790 根', '10 根']);
  });

  it('KG 管材缺实收重量显示未知且不合计，普通 KG 材料使用原数量', async () => {
    await open(
      orderFixture({
        lines: [
          { ...line, source_unit_text: 'KG', actual_purchase_weight_kg: '300', received_weight_kg: null },
          { ...line, id: 'ordinary', raw_bar_length_m: null, source_unit_text: 'KG', received_quantity: '12.25' }
        ]
      })
    );
    expect(cells('materials', ['累计到货'], 0)).toEqual(['—']);
    expect(cells('materials', ['累计到货'], 1)).toEqual(['12.25 kg']);
    expect(totals(['累计到货'])).toEqual(['—']);
  });

  it('不同采购单位不合计并说明原因，缺根数不改变米数', async () => {
    await open(
      orderFixture({
        lines: [
          { ...line, received_bar_count: null },
          {
            ...line,
            id: 'fabric',
            raw_bar_length_m: null,
            source_unit_text: '个',
            actual_purchase_quantity: '10.0000'
          }
        ]
      })
    );
    expect(cells('materials', ['累计到货'], 0)).toEqual(['2,680 米']);
    expect(cells('materials', ['采购数量', '单价（元）'], 1)).toEqual(['10 个', '2.5']);
    expect(totals(['采购数量'])).toEqual(['—']);
    expect(table('materials').find('tfoot [title="不同单位或缺少数量时不合计"]').exists()).toBe(true);
  });

  it('待质检批次的合格和退货保留未确认状态', async () => {
    await open(orderFixture({ inbounds: [{ ...inbound, status: 'PENDING_QUALITY', lines: [inboundLine] }] }));
    await show('inbounds');
    expect(cells('inbounds', inboundReceipts)).toEqual(['2,680 米', '—', '—']);
  });

  it('外币订单的表头和单价写明币种', async () => {
    await open(orderFixture({ currency_code: 'USD', currency_symbol: '$' }));
    expect(cells('materials', ['单价（USD）', '金额（USD）'])).toEqual(['2.5 USD/米', '6,767.00']);
    expect(wrapper.get('header').text()).toContain('采购金额（USD）$6,767.00');
  });
});

describe('材料属性', () => {
  it('打样单三张表都列出规格、材质和颜色，悬停显示相应快照属性', async () => {
    const attributes = {
      part_name: '铁管',
      part_name_snapshot: '铁管',
      specification: '20*20',
      specification_snapshot: '20*20',
      material: '铁',
      material_snapshot: '铁',
      color: '蓝色',
      raw_bar_length_m: null,
      material_selection_snapshot: {
        schema_version: 1,
        name: '铁管',
        template_key: 'TUBE',
        unit_name: '根',
        attributes: { shape: '方管', section_size: '20*20', thickness: '2.0', material: '铁', color: '蓝色' }
      }
    };
    await open(
      orderFixture({
        source_type: 'SAMPLE',
        source_number: 'DY01',
        lines: [{ ...line, ...attributes }],
        inboundLine: attributes,
        returnLine: attributes
      })
    );
    expect(wrapper.get('header').text()).toContain('打样单号DY01');
    expect(cells('materials', ['规格', '材质', '颜色'])).toEqual(['20*20*2.0', '铁', '蓝色']);
    for (const tab of ['materials', 'inbounds', 'returns'] as const) {
      await show(tab);
      if (tab !== 'materials') {
        expect(cells(tab, ['物料 / 规格', '材质 / 颜色'])).toEqual(['铁管20*20', '铁蓝色']);
      }
      const tooltip = wrapper
        .findAllComponents({ name: 'ElTooltip' })
        .find(item => item.props('virtualTriggering') === true)!;
      const cell = table(tab).get('.el-table__body tbody td');
      await cell.trigger('mouseenter');
      expect(tooltip.props()).toMatchObject({ visible: true, virtualRef: cell.element });
      const popper = () => document.querySelector('.material-attributes-popper')?.textContent;
      await vi.waitFor(() => expect(popper()).toContain('厚度2.0'));
      for (const text of ['规格20*20', '材质铁', '颜色蓝色']) expect(popper()).toContain(text);
      await cell.trigger('mouseleave');
      expect(tooltip.props('visible')).toBe(false);
    }
  });
});

describe('状态与完成记录', () => {
  it('批次头部用后端履约状态，但不编造完成记录', async () => {
    await open(batchFixture({ display_status: 'COMPLETED', completed_at: null }));
    expect(status()).toMatchObject({ label: '采购完成', tone: 'done' });
    expect(wrapper.text()).toContain('暂无完成记录');
    expect(wrapper.get('header').text()).toContain('CGZD-1 · 第 1 批 · 正常采购');
  });

  it('旧批次缺少履约状态时沿用采购状态', async () => {
    await open(batchFixture());
    expect(status()).toMatchObject({ label: '采购中', tone: 'active' });
  });

  it('手动完成的批次保留实际完成记录', async () => {
    await open(
      batchFixture({
        status: 'COMPLETED',
        status_display: '已完成采购',
        completed_at: '2026-11-02T02:00:00Z',
        completed_by_name: '原完成人',
        completion_remark: '原完成备注'
      })
    );
    expect(status().label).toBe('采购完成');
    const record = wrapper.get('[aria-label="完成记录"]').text();
    for (const text of ['已完成采购', '原完成人', '2026-11-02 10:00', '原完成备注']) expect(record).toContain(text);
  });

  it.each(['PRODUCTION', 'SAMPLE'])('非批次 %s 订单保持原状态，不读取采购需求', async sourceType => {
    await open(
      batchFixture({
        purchase_group_id: null,
        source_type: sourceType,
        status_display: '原采购中',
        display_status: 'COMPLETED'
      })
    );
    expect(status()).toMatchObject({ label: '原采购中', tone: 'active' });
    expect(fetchGroup).not.toHaveBeenCalled();
  });

  it('列出供应商、产品、交期和来源', async () => {
    await open(
      orderFixture({
        sales_order_number: 'XS-1',
        created_by_name: '采购员甲',
        delivery_dates: ['2026-12-13', '2026-12-12', '2026-12-12'],
        supplier_summary: [
          { id: 's1', supplier_name: '供应商一' },
          { id: 's2', supplier_name: '供应商二' }
        ],
        product_summary: [{ product_name: '遮阳篷', color_name: '藏青' }]
      })
    );
    for (const text of [
      'HT26220',
      '2026-12-12 ～ 2026-12-13',
      '¥6,767.00',
      '生产订单',
      'XS-1',
      '遮阳篷 · 藏青',
      '供应商一、供应商二（共 2 家）',
      '采购员甲',
      '2026-10-20'
    ]) {
      expect(wrapper.text()).toContain(text);
    }
    expect(state.setTabTitle).toHaveBeenCalledWith(expect.anything(), '采购明细');
  });
});

describe('返回、采购表与读取失败', () => {
  it.each([403, 404])('采购需求 %s 时明细仍可看并返回订单列表，恢复后返回采购需求', async code => {
    fetchGroup.mockRejectedValueOnce(httpError(code));
    await open(batchFixture());
    expect(wrapper.text()).toContain('采购需求信息暂不可读，批次明细仍可查看。');
    expect(wrapper.get('header').text()).toContain('已关联采购需求');
    await button(wrapper, '返回采购订单').trigger('click');
    await flushPromises();
    expect(location()).toMatchObject({ name: 'purchase-orders', query: { view: 'orders' } });
    wrapper.unmount();
    await open(batchFixture());
    await button(wrapper, '返回采购需求').trigger('click');
    await flushPromises();
    expect(location()).toMatchObject({ name: 'purchase-group-detail', params: { id: 'group-1' } });
  });

  it('包材批次读包材需求，返回和采购表都带包材范围', async () => {
    state.permissions = ['procurement.manage_packagingpurchase'];
    await open(batchFixture({ purchase_scope: 'PACKAGING' }));
    expect(fetchGroup).toHaveBeenCalledWith('group-1', undefined, true);
    await button(wrapper, '返回采购需求').trigger('click');
    await flushPromises();
    expect(location()).toMatchObject({ name: 'packaging-purchase-detail', params: { id: 'group-1' } });
    wrapper.unmount();
    await open(batchFixture({ purchase_scope: 'PACKAGING' }));
    await button(wrapper, '查看采购表').trigger('click');
    await flushPromises();
    expect(location()).toMatchObject({
      name: 'supplier-purchase-sheets',
      query: { purchase_order_id: 'order-1', purchase_scope: 'PACKAGING' }
    });
  });

  it('包材批次按材料行列出唛头和印刷附件', async () => {
    state.permissions = ['procurement.manage_packagingpurchase'];
    await open(
      batchFixture({
        purchase_scope: 'PACKAGING',
        print_files: [
          { id: 'file-1', purchase_line_id: 'line-1', original_name: '唛头.pdf', content_type: 'application/pdf' }
        ]
      })
    );
    expect(wrapper.text()).toContain('第 1 项 · 上下脚管 · 唛头 / 印刷附件');
    expect(wrapper.text()).toContain('唛头.pdf');
  });

  it('草稿或没有采购表权限时不提供采购表入口', async () => {
    await open(orderFixture({ status: 'DRAFT' }));
    expect(wrapper.text()).not.toContain('查看采购表');
    wrapper.unmount();
    state.permissions = ['procurement.view_purchaseorder'];
    await open();
    expect(wrapper.text()).not.toContain('查看采购表');
  });

  it.each([
    { error: httpError(404, '后端说明'), text: '采购订单不存在或不在可查看范围内。' },
    { error: httpError(403, '后端说明'), text: '当前账号无权查看此采购订单。' },
    { error: httpError(400, '后端说明'), text: '后端说明' },
    { error: new Error('采购订单编号格式不正确。'), text: '采购订单编号格式不正确。' }
  ])('读取失败说明原因并可重试：$text', async ({ error, text }) => {
    fetchOrder.mockRejectedValueOnce(error);
    await open();
    expect(wrapper.text()).toContain(text);
    await button(wrapper, '重新加载').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('CGDD261020001');
  });

  it('切换订单后迟到的旧结果不覆盖新订单', async () => {
    await open();
    let resolve!: (value: never) => void;
    fetchOrder.mockReturnValueOnce(
      new Promise(done => {
        resolve = done;
      })
    );
    await router.push('/purchase-order-detail/order-2');
    fetchOrder.mockResolvedValue(orderFixture({ id: 'order-3', order_number: 'CGDD-3' }));
    await router.push('/purchase-order-detail/order-3');
    await flushPromises();
    resolve(orderFixture({ order_number: '迟到的旧单' }));
    await flushPromises();
    expect(wrapper.get('h1').text()).toContain('CGDD-3');
  });

  it('没有权限时不请求数据', async () => {
    state.permissions = [];
    await open();
    expect(wrapper.text()).toContain('无权查看采购明细');
    expect(fetchOrder).not.toHaveBeenCalled();
  });
});
