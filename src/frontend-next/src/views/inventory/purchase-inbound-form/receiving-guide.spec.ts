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
  fetchDirectReceivingLines: vi.fn(),
  createDirectMaterialReceiving: vi.fn(),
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
    global: { plugins: [ElementPlus], stubs: { PurchaseInboundHistory: true } }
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
  it('按任务收：到了的填数量，补供应商，几样一起选库区，核对后由用户提交', async () => {
    Object.assign(route, {
      name: 'material-purchase-direct-inbound',
      params: { taskId: 'task' },
      query: { material_section: 'HARDWARE' }
    });
    vi.mocked(api.fetchDirectReceivingLines).mockResolvedValue({
      etag: '"v1"',
      data: {
        task_number: 'HT1',
        order_number: '',
        material_section_display: '五金',
        inbounds: [],
        warnings: [],
        suppliers: [{ id: 's', supplier_name: '五金厂', supplier_categories: ['HARDWARE'] }],
        lines: [line('a', '螺丝', { supplier_id: 's' }), line('b', '铆钉'), line('c', '垫片', { supplier_id: 's' })]
      }
    } as never);
    const said = vi.spyOn(ElNotification, 'success').mockImplementation(() => ({ close: vi.fn() }));
    await open();
    expect(bubble().text()).toContain('这次到了哪几样？到了的，把数量填上');
    await fill('第 1 项到货数量', '100');
    await fill('第 2 项到货数量', '50');
    expect(bubble().text()).toContain('已填 2 样');
    await guideAction('都填好了');
    await sayGuide('「铆钉」是哪家供应商送的？');
    await choose('第 2 项供应商', 's');
    await sayGuide('有 2 样还没说放哪');
    await choose('批量材料仓', 'w');
    await sayGuide('放在哪个库区？');
    await choose('批量库区', 'z2');
    await guideAction('帮我填上');
    await sayGuide('对了就点「提交收货」');
    expect(guideList()).toEqual(['螺丝：100 个', '铆钉：50 个']);
    expect(bubble().text()).toContain('放在 五金仓 / 二楼');
    vi.mocked(api.createDirectMaterialReceiving).mockResolvedValue({} as never);
    await submit();
    expect(vi.mocked(api.createDirectMaterialReceiving).mock.lastCall![0].items).toHaveLength(2);
    expect(said).toHaveBeenCalledWith(expect.objectContaining({ title: '收货办好了' }));
    expect(bubble().exists()).toBe(false);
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
