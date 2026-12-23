import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import ElementPlus from 'element-plus';
import { afterEach, expect, it, vi } from 'vitest';
import { fetchPurchaseReceiptRecord } from '@/api/inventory';
import { fetchMaterialStockRecords } from '@/api/materialStockRecords';
import type { MaterialStockRecord } from '@/types/materialStockRecords';
import type { OutboundLine } from '@/types/outboundDocument';
import StockRecords from './index.vue';

vi.mock('@/api/materialStockRecords', () => ({ fetchMaterialStockRecords: vi.fn() }));
vi.mock('@/api/inventory', () => ({ fetchPurchaseReceiptRecord: vi.fn() }));

const base: MaterialStockRecord = {
  id: 'r1',
  origin_id: 'd1',
  source_type: 'MATERIAL_ISSUE',
  task_number: 'HT-005',
  voucher_number: 'LL005',
  item_name: '铆钉',
  specification: '3.0',
  color: '银色',
  actual_quantity: '12.0000',
  stock_unit: '个',
  business_date: '2026-12-15',
  actor_name: '经手人',
  recipient_name: '领用员工',
  warehouse_name: '五金仓',
  zone_name: '一楼',
  note: '',
  movement_label: '车间实发',
  origin_section_display: '',
  counterparty: ''
};
const line: OutboundLine = {
  item_name: '铆钉',
  specification: '3.0',
  color: '银色',
  quantity: '12.0000',
  unit: '个',
  warehouse: '五金仓',
  zone: '一楼',
  movements: ['LL006', 'LL007'].map((number, i) => ({
    number,
    product: '椅子',
    product_color: i ? '深灰' : '藏青',
    quantity: '6',
    actor: '仓库员'
  }))
};

const wrappers: Array<ReturnType<typeof mount>> = [];
async function render(row: MaterialStockRecord, direction: 'IN' | 'OUT', showOther = false) {
  vi.mocked(fetchMaterialStockRecords).mockResolvedValue({ data: [row], total: 1, show_other: showOther });
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/list', component: { render: () => null } }]
  });
  await router.push('/list');
  const wrapper = mount(StockRecords, {
    props: { direction },
    global: {
      plugins: [ElementPlus, router],
      stubs: {
        ElDatePicker: true,
        PurchaseInboundHistory: true,
        AppWindowDialog: { props: ['modelValue'], template: '<div v-if="modelValue" role="dialog"><slot/></div>' }
      }
    }
  });
  wrappers.push(wrapper);
  await flushPromises();
  const tab = (text: string) => wrapper.findAll('[role="tab"]').find(item => item.text() === text);
  return { wrapper, tab };
}

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
  vi.clearAllMocks();
});

it('按子单和材料分类查询，选择后展示整单明细，保留每行的原单', async () => {
  const { wrapper, tab } = await render(
    {
      ...base,
      outbound: { number: 'LL005', workshop: '装配车间', lines: [line, { ...line, item_name: '铁垫片', zone: '二楼' }] }
    },
    'OUT'
  );
  await wrapper.get('input[aria-label="品名、规格或原单号"]').setValue('LL007');
  await wrapper.get('form').trigger('submit');
  await flushPromises();
  await tab('五金')!.trigger('click');
  await flushPromises();
  expect(fetchMaterialStockRecords).toHaveBeenLastCalledWith(
    expect.objectContaining({ direction: 'OUT', section: 'HARDWARE', q: 'LL007', page: 1 }),
    expect.anything()
  );
  const rows = wrapper.findAll('tbody tr.el-table__row');
  expect(rows).toHaveLength(1);
  expect(rows[0]!.text()).toContain('LL005');
  expect(rows[0]!.text()).toContain('装配车间');
  expect(rows[0]!.get('.product-list-summary__label').text()).toBe('铆钉');
  expect(rows[0]!.get('.product-list-summary__count').text()).toBe('+1');
  await rows[0]!.get('[data-action="view"]').trigger('click');
  await flushPromises();
  const dialog = wrapper.get('[role="dialog"]');
  expect(dialog.findAll('tbody tr.el-table__row')).toHaveLength(2);
  expect(dialog.text()).toContain('铁垫片');
  expect(dialog.text()).toContain('二楼');
  expect(dialog.get('.product-list-summary__label').text()).toBe('LL006');
  expect(dialog.get('.product-list-summary__count').text()).toBe('+1');
  expect(dialog.text()).toContain('12 个');
});

it('入库保留原单明细和实收数量列', async () => {
  const { wrapper } = await render({ ...base, movement_label: '普通收料', voucher_number: 'RK005' }, 'IN');
  expect(wrapper.text()).toContain('实收数量');
  await wrapper.get('[data-action="view"]').trigger('click');
  expect(wrapper.get('[role="dialog"]').text()).toContain('RK005');
  expect(wrapper.find('.outbound-lines').exists()).toBe(false);
  expect(fetchPurchaseReceiptRecord).not.toHaveBeenCalled();
});

it('采购入库另取原采购收货单，关掉或换一行后迟到的结果作废', async () => {
  const { wrapper } = await render({ ...base, movement_label: '采购入库' }, 'IN');
  let finish!: (value: never) => void;
  vi.mocked(fetchPurchaseReceiptRecord).mockReturnValueOnce(
    new Promise(resolve => {
      finish = resolve;
    })
  );
  await wrapper.get('[data-action="view"]').trigger('click');
  expect(fetchPurchaseReceiptRecord).toHaveBeenCalledWith('d1', 'PURCHASE');
  vi.mocked(fetchPurchaseReceiptRecord).mockRejectedValueOnce(new Error('x'));
  await wrapper.get('[data-action="view"]').trigger('click');
  await flushPromises();
  expect(wrapper.get('[role="dialog"]').text()).toContain('读取原采购收货单失败');
  finish({ source: 'PURCHASE', data: { purchase_order_id: 'old' } } as never);
  await flushPromises();
  expect(wrapper.findComponent({ name: 'PurchaseInboundHistory' }).exists()).toBe(false);
});

it('有历史其他材料时才显示该分区；切换分区和重置都停留在当前分区', async () => {
  const { tab: plain } = await render(base, 'IN');
  expect(plain('其他材料')).toBeUndefined();
  const { wrapper, tab } = await render(base, 'IN', true);
  await tab('其他材料')!.trigger('click');
  await flushPromises();
  await wrapper.get('input[aria-label="生产任务单号"]').setValue(' HT-1 ');
  // 没点查询的条件不随翻页、换分区生效
  expect(fetchMaterialStockRecords).toHaveBeenLastCalledWith(
    expect.objectContaining({ section: 'OTHER', task_number: '' }),
    expect.anything()
  );
  await wrapper.get('form').trigger('submit');
  expect(fetchMaterialStockRecords).toHaveBeenLastCalledWith(
    expect.objectContaining({ section: 'OTHER', task_number: 'HT-1' }),
    expect.anything()
  );
  await wrapper.get('[data-list-reset]').trigger('click');
  expect(fetchMaterialStockRecords).toHaveBeenLastCalledWith(
    expect.objectContaining({ section: 'OTHER', task_number: '' }),
    expect.anything()
  );
});
