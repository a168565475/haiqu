import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElMessage, ElNotification, ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/inventory';
import { bubble, guideAction, guideList, page, sayGuide } from '@/test/guide';
import InboundForm from './index.vue';

const route = vi.hoisted(() => ({
  name: '',
  params: {} as Record<string, string>,
  query: {} as Record<string, string>
}));
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ push: vi.fn() }) }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { id: 7 },
    initialized: true,
    identityReady: true,
    identityGeneration: 0,
    identityRequestGeneration: 0,
    hasPermission: () => true
  })
}));
vi.mock('@/api/inventory', () => ({
  fetchDeliveryLines: vi.fn(),
  createDelivery: vi.fn(),
  fetchMaterialReceivingOptions: vi.fn(),
  fetchEligibleMaterialPurchaseOrders: vi.fn(),
  fetchEligibleMaterialLinesWithVersion: vi.fn(),
  createMaterialReceiving: vi.fn(),
  createSampleMaterialReceiving: vi.fn(),
  fetchProcurementInboundOrders: vi.fn()
}));

const line = (id: string, name: string, extra = {}) => ({
  id,
  part_name: name,
  category: '五金件',
  unit: '个',
  demand_quantity: '200',
  purchased_quantity: '200',
  received_quantity: '0',
  remaining_quantity: '200',
  line_number: 1,
  section_title: '',
  section_type: '',
  material: '',
  raw_material: '',
  supplier_id: null,
  supplier_name: '',
  specification: '',
  pinyin_search: '',
  ...extra
});
let wrapper: VueWrapper;
async function open() {
  window.history.replaceState({ guide: true }, '');
  wrapper = mount(InboundForm, {
    attachTo: document.body,
    global: { plugins: [ElementPlus] }
  });
  await vi.waitFor(() => expect(bubble().exists()).toBe(true));
}
async function fill(label: string, value: string) {
  const input = page.get<HTMLInputElement>(`input[aria-label="${label}"]`);
  input.element.focus();
  await input.setValue(value);
  input.element.blur();
  await flushPromises();
}
async function choose(label: string, value: string) {
  const select = wrapper.findAllComponents(ElSelect).find(item => item.props('ariaLabel') === label)!;
  select.vm.$emit('update:modelValue', value);
  select.vm.$emit('change', value);
  await flushPromises();
}
const submit = async () => {
  await page.get('.submit-bar .el-button--primary').trigger('click');
  await flushPromises();
};

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  vi.spyOn(ElMessage, 'success').mockReturnValue({ close: vi.fn() });
  vi.mocked(api.fetchMaterialReceivingOptions).mockResolvedValue({
    warehouses: [{ id: 'w', warehouse_name: '五金仓' }],
    zones: [
      { id: 'z1', warehouse: 'w', zone_name: '一楼' },
      { id: 'z2', warehouse: 'w', zone_name: '二楼' }
    ]
  } as never);
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
  window.history.replaceState(null, '');
});

describe('教我收货', () => {
  const ordered = (supplierId: string, name: string, quantity: string) => ({
    supplier_totals: [
      {
        supplier_id: supplierId,
        supplier_name: name,
        purchased_quantity: quantity,
        received_quantity: '0',
        remaining_quantity: quantity
      }
    ]
  });
  function task(lines: object[], pending: { id: string; supplier_name: string }[]) {
    Object.assign(route, { name: 'material-purchase-direct-inbound', params: { taskId: 'task' }, query: {} });
    vi.mocked(api.fetchDeliveryLines).mockResolvedValue({
      etag: '"v1"',
      data: {
        task_number: 'HT1',
        order_number: '',
        inbounds: [],
        warnings: [],
        suppliers: [{ id: 's', supplier_name: '五金厂', supplier_categories: ['HARDWARE'] }],
        pending_suppliers: pending,
        lines: lines.map(item => ({ material_section: 'HARDWARE', material_section_display: '五金', ...item }))
      }
    } as never);
  }

  /** 在面板上点选再确定 */
  async function pick(...labels: string[]) {
    for (const label of labels) {
      await page
        .findAll('.picker-option')
        .find(item => item.text().startsWith(label))!
        .trigger('click');
    }
    await page.get('.source-picker .el-button--primary').trigger('click');
    await flushPromises();
  }

  it('按任务收：先选材料，数量已经带出只改对不上的，几样一起选库区，核对后由用户提交', async () => {
    task(
      [
        line('a', '螺丝', ordered('s', '五金厂', '200')),
        line('b', '铆钉', ordered('s', '五金厂', '50')),
        line('c', '网布', {
          ...ordered('t', '布厂', '30'),
          material_section: 'FABRIC',
          material_section_display: '布面'
        })
      ],
      [
        { id: 's', supplier_name: '五金厂' },
        { id: 't', supplier_name: '布厂' }
      ]
    );
    const said = vi.spyOn(ElNotification, 'success').mockImplementation(() => ({ close: vi.fn() }));
    await open();
    expect(bubble().text()).toContain('这次到的是什么材料？');
    await pick('五金');
    await sayGuide('下过单的，数量已经带出来了');
    expect(bubble().text()).toContain('现在填了 2 样');
    await fill('第 2 项到货数量', '40');
    await guideAction('数目都对了');
    await sayGuide('有 2 样还没说放哪');
    await choose('没选位置的放在', 'z2');
    await sayGuide('对了就点「提交收货」');
    expect(guideList()).toEqual(['螺丝：200 个', '铆钉：40 个']);
    expect(bubble().text()).toContain('放在 五金仓 / 二楼');
    vi.mocked(api.createDelivery).mockResolvedValue({ sections: [] });
    await submit();
    const sent = vi.mocked(api.createDelivery).mock.lastCall![0].items;
    expect(sent.map(item => [item.line_key, item.supplier_id, item.received_quantity])).toEqual([
      ['a', 's', '200'],
      ['b', 's', '40']
    ]);
    expect(said).toHaveBeenCalledWith(expect.objectContaining({ title: '收货办好了' }));
    expect(bubble().exists()).toBe(false);
  });

  it('按任务收没下采购单的货：到了的填数量，再选是哪家送的', async () => {
    task([line('a', '螺丝', { purchased_quantity: '', suggested_supplier_category: 'HARDWARE' })], []);
    await open();
    expect(bubble().text()).toContain('这次到了哪几样？到了的，把数量填上');
    await fill('第 1 项到货数量', '100');
    expect(bubble().text()).toContain('现在填了 1 样');
    await guideAction('数目都对了');
    await sayGuide('「螺丝」是哪家供应商送的？');
    await choose('第 1 项供应商', 's');
    await sayGuide('「螺丝」放在哪？');
  });

  it('打样的料要全部到齐才能收，不让去掉勾', async () => {
    Object.assign(route, { name: 'material-purchase-inbound', params: { purchaseOrderId: 'po' }, query: {} });
    vi.mocked(api.fetchEligibleMaterialPurchaseOrders).mockResolvedValue([
      { id: 'po', order_number: 'CG1', source_type: 'SAMPLE' }
    ] as never);
    vi.mocked(api.fetchEligibleMaterialLinesWithVersion).mockResolvedValue({
      etag: '"v1"',
      data: [line('a', '螺丝', { suggested_warehouse_id: 'w' })]
    } as never);
    await open();
    expect(bubble().text()).toContain('打样的材料要全部到齐才能入库');
    await guideAction('都到齐了');
    await sayGuide('「螺丝」放在哪个库区？');
  });

  it('按采购单收：没到的去掉勾，多收的要写原因', async () => {
    Object.assign(route, { name: 'material-purchase-inbound', params: { purchaseOrderId: 'po' }, query: {} });
    vi.mocked(api.fetchEligibleMaterialPurchaseOrders).mockResolvedValue([
      { id: 'po', order_number: 'CG1', source_type: 'PRODUCTION' }
    ] as never);
    vi.mocked(api.fetchEligibleMaterialLinesWithVersion).mockResolvedValue({
      etag: '',
      data: [line('a', '螺丝', { suggested_warehouse_id: 'w' }), line('b', '铆钉')]
    } as never);
    await open();
    expect(bubble().text()).toContain('没到的，把前面的勾去掉');
    await page.findAll<HTMLInputElement>('.receiving-table tbody .el-checkbox input')[1]!.setValue(false);
    expect(bubble().text()).toContain('现在勾了 1 样，一共 2 样');
    await guideAction('勾好了');
    await sayGuide('看「本次到货数量」对不对');
    await fill('第 1 项到货数量', '210');
    await guideAction('数目都对了');
    await sayGuide('「螺丝」比采购的多，写一下为什么多收');
    await fill('第 1 项差异说明', '供应商多送');
    await sayGuide('「螺丝」放在哪个库区？');
    await choose('第 1 项库区', 'z1');
    await sayGuide('对了就点「提交收货」');
    expect(guideList()).toEqual(['螺丝：210 个']);
  });
});
