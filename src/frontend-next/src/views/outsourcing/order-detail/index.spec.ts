import { proxyRefs } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElMessage } from 'element-plus';
import { AxiosError, CanceledError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/tubeOutsourcing';
import * as receiptApi from '@/api/tubeReceipts';
import * as printApi from '@/api/cutPiecePrinting';
import { useAuthStore } from '@/stores/auth';
import type { TubeOrderDetail, TubePendingAction } from '@/types/tubeOutsourcing';
import ProcessingMaterialDetails from '@/components/inventory/ProcessingMaterialDetails.vue';
import type { MaterialSelectionSnapshot } from '@/types/materialCatalog';
import type { EffectiveAccess } from '@/types/access';
import type { OrderDetailPage as DetailPage } from './use-order-detail';
import OrderDetailPage from './index.vue';

const routing = vi.hoisted(() => ({
  push: vi.fn(),
  route: {
    params: { id: 'order-1' },
    query: {} as Record<string, string>,
    meta: {} as { outsourcingWorkspace?: string }
  }
}));
const permission = vi.hoisted(() => ({ followed: false }));
vi.mock('vue-router', () => ({ useRoute: () => routing.route, useRouter: () => routing }));
vi.mock('@/stores/auth', async () => {
  const { reactive } = await import('vue');
  const state = reactive({
    user: {
      id: 7,
      is_superuser: false,
      display_name: '真实经办人',
      effective_access: undefined as EffectiveAccess | undefined
    },
    initialized: true,
    identityReady: true,
    identityGeneration: 1,
    identityRequestGeneration: 1,
    hasPermission: (name: string) => (permission.followed ? name === 'outsourcing.view_outsourcingorder' : true)
  });
  return { useAuthStore: () => state };
});
const auth = useAuthStore();
function resetIdentity() {
  Object.assign(auth, {
    user: { id: 7, is_superuser: false, display_name: '真实经办人' },
    initialized: true,
    identityReady: true,
    identityGeneration: 1,
    identityRequestGeneration: 1
  });
}
vi.mock('@/api/tubeOutsourcing', () => ({
  fetchTubeOrder: vi.fn(),
  cancelTubeOrder: vi.fn(),
  findTubeAction: vi.fn()
}));
vi.mock('@/api/tubeReceipts', () => ({ fetchTubeReceiptPreview: vi.fn() }));
vi.mock('element-plus', async original => ({
  ...(await original<typeof import('element-plus')>()),
  ElMessage: { closeAll: vi.fn(), warning: vi.fn(), success: vi.fn() }
}));

const key = 'tube-outsourcing-action:v1:7:order-1';
const base: TubeOrderDetail = {
  id: 'order-1',
  order_number: 'WF-real',
  status: 'PENDING_DISPATCH',
  version: 1,
  etag: '"order-1:v1"',
  created: false,
  client_request_id: 'creation-id',
  source_kind: 'RAW_PIPE',
  source_label: '原材料',
  schedule_product_id: 'plan-1',
  product_line_id: 'product-1',
  planned_dispatch_date: '2026-09-30',
  expected_return_date: '2026-10-15',
  total_quantity: '20',
  planned_amount: '5.00',
  total_stock_quantity: '2',
  total_meters: '13.10',
  total_area_sqm: null,
  task_order_number: 'DD-real',
  task_number: 'SC-real',
  schedule_number: 'PC-real',
  product_number: 'CP-real',
  item_number: 'HT-real',
  product_name: '真实测试产品',
  quantity: '1000',
  unit: '把',
  color: '黑色',
  zone_id: 'zone-1',
  zone_name: 'A区',
  warehouse_name: '原料管材仓',
  craft_name: '喷塑',
  remark: '原单备注',
  created_at: '2026-09-30T08:00:00+08:00',
  created_by_name: '建单员工',
  actual_dispatch_date: null,
  dispatched_at: null,
  dispatched_by_name: '',
  cancelled_at: null,
  cancelled_by_name: '',
  cancel_remark: '',
  permissions: { can_dispatch: true, can_cancel: true },
  lines: [
    {
      id: 'line-1',
      component_identity: 'component-1',
      part_name: '前腿管',
      factory_id: 'factory-1',
      factory_name: '加工厂甲',
      quantity: '20',
      price_unit: 'PIECE',
      unit_area_sqm: null,
      line_area_sqm: null,
      unit_price: '0.25',
      planned_amount: '5.00',
      stock_quantity: '2',
      meters: '13.10',
      material: 'Q195',
      specification: 'Φ22',
      thickness: '0.8',
      cutting_length_mm: '650',
      raw_color: '本色',
      spray_color: '黑色',
      pieces_per_bar: '10',
      raw_bar_length_m: '6.55',
      current_reported_minimum: null,
      operations: [],
      basis_blockers: []
    }
  ]
};
// 委外总单：本页只办理取消；收发由总单组件分次办理。
const planOrder: TubeOrderDetail = { ...structuredClone(base), is_plan: true };
// 总单下已发出的批次单：只读查看。故意给出动作权限，验证页面仍不提供任何写入口。
const batch: TubeOrderDetail = {
  ...structuredClone(base),
  status: 'PROCESSING',
  plan_id: 'plan-order',
  actual_dispatch_date: '2026-10-01',
  dispatched_by_name: '仓库发料员'
};
const httpError = (status: number) =>
  Object.assign(new AxiosError('接口错误'), { response: { status, data: { error: { message: `状态 ${status}` } } } });
const hardwareMaterials = [
  {
    id: 'material-1',
    bom_line_id: 'bom-hardware-1',
    component_identity: 'component-1',
    order_line_id: 'line-1',
    part_name: '前腿管',
    factory_id: 'factory-1',
    factory_name: '加工厂甲',
    quantity: '12.3456',
    unit: '个',
    material_number: 'WJ-001',
    name: '固定螺母',
    specification: 'M6',
    material: '碳钢',
    color: '本色',
    zone_id: 'hardware-zone',
    zone_name: '五金A区',
    warehouse_id: 'hardware-warehouse',
    warehouse_name: '五金仓'
  }
];
const auxiliarySnapshot: MaterialSelectionSnapshot = {
  schema_version: 1,
  catalog_id: 'aux-catalog',
  catalog_version: 'saved-version',
  name: '保存织带',
  category_key: 'AUXILIARY',
  template_key: 'AUXILIARY',
  scope: 'BASE',
  processing_state: 'RAW',
  processing_stage: 'RAW',
  unit_id: 'meter',
  unit_name: '米',
  attributes: { material: '涤纶', color: '黑色' },
  display_name: '保存织带'
};
function result(requestId: string): TubeOrderDetail {
  return {
    ...structuredClone(planOrder),
    version: 2,
    etag: '"order-1:v2"',
    status: 'CANCELLED',
    action: {
      id: 'action-1',
      kind: 'CANCEL',
      client_request_id: requestId,
      confirmed_at: '2026-09-30T10:00:00+08:00',
      actor_name: '真实经办人'
    }
  };
}
function cancelRecord(requestId: string): TubePendingAction {
  return {
    order_id: 'order-1',
    kind: 'CANCEL',
    etag: '"order-1:v1"',
    payload: { client_request_id: requestId, remark: '' }
  };
}
const planStub = (name: string) => ({
  name,
  props: ['order', 'warehouse', 'readOnly', 'blocked', 'entryAction'],
  emits: ['updated', 'refresh', 'cancel'],
  template: `<div data-testid="${name}" />`
});
const wrappers: ReturnType<typeof mount>[] = [];
// 总单组件默认使用替身，只核本页的读取、取消与待核对流程；需要完整总单展示的用例传 realPlans。
async function mountPage(props: { printTracking?: boolean } = {}, realPlans = false) {
  const stubs = {
    AppWindowDialog: {
      name: 'AppWindowDialog',
      props: ['modelValue', 'title'],
      template: '<div v-if="modelValue" :aria-label="title"><slot /><slot name="footer" /></div>'
    },
    ...(realPlans
      ? {}
      : {
          TubeOutsourcingPlanDetail: planStub('TubeOutsourcingPlanDetail'),
          SewingGroupPlanDetail: planStub('SewingGroupPlanDetail')
        })
  };
  const wrapper = mount(OrderDetailPage, { props, global: { plugins: [ElementPlus], stubs } });
  wrappers.push(wrapper);
  await flushPromises();
  return { wrapper, vm: proxyRefs((wrapper.vm as unknown as { page: DetailPage }).page) };
}
function buttons(wrapper: ReturnType<typeof mount>) {
  return wrapper.findAll('button').map(button => button.text());
}
beforeEach(() => {
  routing.route.params.id = 'order-1';
  vi.resetAllMocks();
  localStorage.clear();
  resetIdentity();
  permission.followed = false;
  routing.route.query = {};
  routing.route.meta = {};
  vi.mocked(receiptApi.fetchTubeReceiptPreview).mockRejectedValue(httpError(403));
  vi.mocked(api.fetchTubeOrder).mockResolvedValue(structuredClone(planOrder));
  vi.mocked(api.findTubeAction).mockRejectedValue(httpError(404));
  vi.mocked(api.cancelTubeOrder).mockImplementation(async (_, payload) => result(payload.client_request_id));
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
  vi.restoreAllMocks();
});

describe('委外总单详情展示', () => {
  it.each(['warehouse', 'workshop'])('%s 管材合单详情直接看各款，仅车间可预览整单喷塑计划', async workspace => {
    routing.route.meta.outsourcingWorkspace = workspace;
    const members = ['湖蓝', '卡其'].map((color, i) => ({
      ...structuredClone(base),
      id: `order-${i + 1}`,
      product_line_id: `product-${i}`,
      is_plan: true,
      sewing_group_id: base.id,
      color,
      product_name: '行军床',
      total_area_sqm: i ? '4.50' : '3.00',
      planned_amount: i ? '4.50' : '3.00',
      plan_summary: {
        bom_quantity: i ? '18' : '12',
        planned_quantity: i ? '18' : '12',
        dispatched_quantity: '15',
        received_quantity: i ? '13' : '17',
        dispatch_progress: i ? (100 * 15) / 18 : 125,
        receipt_progress: i ? (100 * 13) / 18 : 100
      },
      lines: base.lines.map(line => ({
        ...line,
        id: `pipe-${i}`,
        powder_stock_key: 'same',
        bom_quantity: i ? '18' : '12',
        dispatched_quantity: '15',
        received_quantity: i ? '13' : '17',
        purchase_reference: {
          quantity: i ? null : '10',
          unit: '支' as const,
          purchased_quantity: null,
          purchase_unit: '根',
          conversion_note: '按各款换算'
        },
        unit_area_sqm: '0.25',
        line_area_sqm: i ? '4.50' : '3.00',
        planned_amount: i ? '4.50' : '3.00',
        quantity: i ? '18' : '12',
        factory_name: '喷塑厂',
        part_name: '床边管'
      }))
    }));
    const sewing_products = members.map((m, i) => ({
      ...m,
      schedule_product_id: `schedule-${i}`,
      line_number: i + 1,
      product_color_display: m.color
    }));
    const orders = members.map(m => ({ ...m, sewing_products })) satisfies TubeOrderDetail[];
    vi.mocked(api.fetchTubeOrder).mockImplementation(async id => orders.find(o => o.id === id)!);
    const { wrapper } = await mountPage({}, true);
    expect(wrapper.find('[aria-label="详情产品颜色"]').exists()).toBe(false);
    const details = wrapper.get('details.powder-members');
    const overview = wrapper.get('.sewing-group-detail .plan-summary');
    expect(overview.text()).toContain('计划委外30 支');
    expect(overview.text()).toContain('入库进度83.3333%');
    const combinedTable = wrapper.get('.sewing-group-detail .plan-parts-table');
    const headers = combinedTable.findAll('th').map(th => th.text());
    expect(headers).toEqual(
      details
        .get('.plan-parts-table')
        .findAll('th')
        .map(th => th.text())
    );
    expect(combinedTable.findAll('tbody tr')).toHaveLength(1);
    const values = Object.fromEntries(combinedTable.findAll('td').map((td, i) => [headers[i], td.text()]));
    expect(values).toMatchObject({
      部位: '床边管',
      材质: 'Q195',
      规格: 'Φ22',
      '厚度 mm': '0.8',
      喷塑颜色: '黑色',
      'BOM数量（支）': '30',
      '采购入库参考（支）': '—',
      '计划数量（支）': '30',
      累计实发: '30',
      累计入库: '30'
    });
    if (workspace === 'warehouse') {
      expect(headers).not.toContain('计划金额（元）');
      expect(overview.text()).not.toMatch(/喷塑总面积|计划加工金额/);
      expect(details.text()).toContain('行军床 · 湖蓝');
      expect(details.text()).toContain('行军床 · 卡其');
      expect(wrapper.find('button[aria-label="打印喷塑计划"]').exists()).toBe(false);
      expect(wrapper.find('[data-testid="outsourcing-pdf-download"]').exists()).toBe(false);
      return;
    }
    expect(overview.text()).toContain('喷塑总面积7.5 ㎡');
    expect(overview.text()).toContain('计划加工金额7.5 元');
    expect(values).toMatchObject({
      '单支面积（㎡）': '0.25',
      '计划面积（㎡）': '7.5',
      计划单价: '0.25 元/支',
      '计划金额（元）': '7.5'
    });
    expect(details.text()).toContain('行军床 · 湖蓝');
    expect(details.text()).toContain('行军床 · 卡其');
    await wrapper.get('button[aria-label="打印喷塑计划"]').trigger('click');
    await flushPromises();
    expect(wrapper.get('[data-section="spray"]').findAll('[data-spray-row]')).toHaveLength(1);
    expect(wrapper.get('[data-spray-row]').findAll('td')[6]!.text()).toBe('30');
    expect(wrapper.find('[data-testid="outsourcing-pdf-download"]').exists()).toBe(true);
  });
  it('车间车缝合单显示总量和各色，本厂部位按材质和单价合计，取消仍列出全部产品', async () => {
    const members = ['湖蓝', '卡其'].map((color, i) => ({
      ...structuredClone(base),
      id: `order-${i + 1}`,
      status: i === 0 ? 'COMPLETED' : 'PROCESSING',
      sewing_group_id: base.id,
      is_plan: true,
      sewing_inputs: true,
      part_flow: true,
      category: 'cutting' as const,
      source_kind: 'CUTTING' as const,
      craft_name: '车缝',
      color,
      product_name: '空心椅',
      lines: [],
      inputs: [],
      internal_sewing_parts: [
        {
          component_identity: `seat-${i}`,
          fabric_plan_part_key: 'seat',
          part_name: '椅面',
          specification: '46×46',
          unit: '套',
          bom_quantity: '20',
          quantity: 20,
          unit_price: '0.20',
          factory_name: '本厂',
          pieces: [
            {
              component_identity: `piece-${i}`,
              bom_line_id: `bom-${i}`,
              parent_component_identity: `seat-${i}`,
              parent_name: '椅面',
              part_name: '中贴',
              specification: '20×10',
              unit: '片',
              pieces_per_part: 2,
              target_quantity: '40',
              dispatched_quantity: null,
              factory_id: 'own',
              factory_name: '本厂'
            }
          ]
        },
        ...(i
          ? [
              {
                component_identity: 'bag',
                fabric_plan_part_key: 'bag',
                part_name: '外袋',
                specification: '10×10',
                unit: '套',
                bom_quantity: '20',
                quantity: 20,
                unit_price: '0.30',
                factory_name: '本厂'
              }
            ]
          : [])
      ],
      permissions: { ...base.permissions, can_edit_quantity: true },
      plan_summary: {
        bom_quantity: '20',
        planned_quantity: '20',
        dispatched_quantity: null,
        received_quantity: String(20 - i * 10),
        dispatch_progress: null,
        receipt_progress: i === 0 ? 100 : 50,
        quantity_totals: [
          {
            unit: '套',
            bom_quantity: '20',
            planned_quantity: '20',
            dispatched_quantity: '20',
            received_quantity: String(20 - i * 10)
          }
        ]
      }
    }));
    const sewing_products = members.map((m, i) => ({
      ...m,
      schedule_product_id: `schedule-${i}`,
      line_number: i + 1,
      product_color_display: m.color
    }));
    const orders = members.map(m => ({ ...m, sewing_products })) satisfies TubeOrderDetail[];
    vi.mocked(api.fetchTubeOrder).mockImplementation(async id => orders.find(o => o.id === id)!);
    const { wrapper, vm } = await mountPage({}, true);
    expect(wrapper.find('button[aria-label="打印喷塑计划"]').exists()).toBe(false);
    expect(wrapper.get('header').text()).not.toContain('入库达标');
    expect(wrapper.get('header').text()).not.toContain('车间裁片直发');
    expect(wrapper.find('[aria-label="详情产品颜色"]').exists()).toBe(false);
    expect(wrapper.get('.plan-summary').text()).toContain('累计入库30 套');
    expect(wrapper.get('.group-member').text()).toContain('湖蓝');
    expect(wrapper.get('.group-member').text()).toContain('卡其');
    const rows = wrapper.get('.plan-parts-table').findAll('tbody tr');
    expect(rows).toHaveLength(2);
    expect(rows[0]!.text()).toContain('椅面');
    expect(rows[0]!.text()).toContain('40');
    expect(rows[1]!.text()).toContain('外袋');
    expect(rows[1]!.text()).toContain('20');
    expect(wrapper.findAll('h2').map(h => h.text())).not.toContain('委外部位');
    const pieces = wrapper.get('.plan-input-table').findAll('tbody tr');
    expect(pieces).toHaveLength(1);
    expect(
      pieces[0]!
        .findAll('td')
        .slice(-2)
        .map(cell => cell.text())
    ).toEqual(['80', '—']);
    expect(pieces[0]!.text()).toContain('中贴');
    for (const order of orders) order.status = 'PENDING_DISPATCH';
    await vm.loadDetail();
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(b => b.text() === '取消委外总单')!
      .trigger('click');
    const cancel = wrapper.get('.cancel-confirm');
    expect(cancel.text()).toContain('湖蓝');
    expect(cancel.text()).toContain('卡其');
    expect(cancel.text()).not.toContain('原单数量');
  });

  it('跟单丝印入口复用外发详情和表格，刷新只走跟单接口', async () => {
    const printOrder = {
      ...base,
      is_plan: true,
      screen_print_pieces: true,
      part_flow: true,
      craft_name: '丝印',
      source_kind: 'CUTTING' as const
    };
    const fetchPrint = vi.spyOn(printApi, 'fetchPrintOrder').mockResolvedValue(printOrder);
    localStorage.setItem(key, '仓库操作缓存');
    const { wrapper } = await mountPage({ printTracking: true }, true);
    expect(wrapper.get('h1').text()).toBe('裁片丝印外发单');
    expect(wrapper.get('.order-content .plan-parts-table table').text()).toContain('丝印单价');
    expect(wrapper.text()).not.toContain(printOrder.schedule_number);
    expect(wrapper.findAll('button').map(button => button.text())).not.toContain('材料发出');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '刷新')!
      .trigger('click');
    await flushPromises();
    expect(fetchPrint).toHaveBeenCalledTimes(2);
    expect(receiptApi.fetchTubeReceiptPreview).not.toHaveBeenCalled();
    expect(api.fetchTubeOrder).not.toHaveBeenCalled();
    expect(localStorage.getItem(key)).toBe('仓库操作缓存');
  });
  it('跟单关联管材详情返回已有排产入口，不跳独立委外列表', async () => {
    permission.followed = true;
    auth.user!.effective_access = {
      active: true,
      is_superuser: false,
      roles: [],
      version: 'followed',
      legacy_sources: [],
      actions: {
        'outsourcing.view_outsourcingorder': { scopes: ['FOLLOWED'], sources: [{ type: 'ROLE', scope: 'FOLLOWED' }] }
      }
    };
    const { wrapper } = await mountPage();
    await wrapper
      .findAll('button')
      .find(button => button.text() === '返回排产')!
      .trigger('click');
    expect(routing.push).toHaveBeenCalledWith({ name: 'workshop-scheduling' });
  });
  it('总单回货预览成功时直接采用预览中的总单，不重复读取详情', async () => {
    const order = structuredClone(planOrder);
    vi.mocked(receiptApi.fetchTubeReceiptPreview).mockResolvedValue({
      order,
      etag: order.etag,
      can_receive: true,
      blockers: [],
      actor_name: '仓管',
      today: '2026-10-01',
      warehouses: [],
      zones: []
    });
    const { wrapper, vm } = await mountPage();
    expect(receiptApi.fetchTubeReceiptPreview).toHaveBeenCalledWith('order-1');
    expect(api.fetchTubeOrder).not.toHaveBeenCalled();
    expect(vm.detail).toEqual(order);
    expect(wrapper.getComponent({ name: 'TubeOutsourcingPlanDetail' }).props()).toMatchObject({
      order,
      warehouse: false,
      blocked: false
    });
  });
  it('旧链接带动作参数时照常打开总单，不自行打开写入弹窗', async () => {
    routing.route.query = { action: 'dispatch' };
    const { wrapper, vm } = await mountPage({}, true);
    expect(wrapper.find('.plan-detail').exists()).toBe(true);
    const dialogs = wrapper.findAllComponents({ name: 'AppWindowDialog' });
    expect(dialogs.length).toBeGreaterThan(0);
    expect(dialogs.map(item => item.props('modelValue'))).not.toContain(true);
    expect(vm.dialog).toBe('');
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
  });
  it('预览服务器错误不降级为普通详情读取', async () => {
    vi.mocked(receiptApi.fetchTubeReceiptPreview).mockRejectedValue(httpError(500));
    const { vm } = await mountPage();
    expect(vm.readError).toBe('状态 500');
    expect(vm.detail).toBeNull();
    expect(api.fetchTubeOrder).not.toHaveBeenCalled();
  });
  it('较旧详情请求不覆盖刷新后的新版', async () => {
    const { vm } = await mountPage();
    let finish!: (value: TubeOrderDetail) => void;
    vi.mocked(api.fetchTubeOrder)
      .mockReturnValueOnce(
        new Promise(resolve => {
          finish = resolve;
        })
      )
      .mockResolvedValueOnce({ ...structuredClone(planOrder), etag: '"order-1:v2"' });
    const old = vm.loadDetail();
    await flushPromises();
    await vm.loadDetail();
    finish(structuredClone(planOrder));
    await old;
    expect(vm.detail?.etag).toBe('"order-1:v2"');
  });
  it('旧预览403不在新身份下发起普通详情GET', async () => {
    let reject!: (cause: unknown) => void;
    vi.mocked(receiptApi.fetchTubeReceiptPreview).mockImplementationOnce(
      () =>
        new Promise((_, fail) => {
          reject = fail;
        })
    );
    await mountPage();
    auth.identityRequestGeneration += 1;
    reject(httpError(403));
    await flushPromises();
    expect(api.fetchTubeOrder).not.toHaveBeenCalled();
    expect(ElMessage.warning).not.toHaveBeenCalled();
  });
});

describe('总单下批次单只读详情', () => {
  it('批次单只读展示，不提供发出、入库、取消或重建入口', async () => {
    routing.route.query = { action: 'dispatch' };
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(structuredClone(batch));
    const { wrapper, vm } = await mountPage();
    expect(wrapper.find('[data-testid="TubeOutsourcingPlanDetail"]').exists()).toBe(false);
    expect(wrapper.get('.batch-facts').text()).toContain('WF-real');
    expect(wrapper.get('.batch-state').text()).toBe('本批已发出 · 回货在委外总单中分次登记');
    expect(wrapper.get('.batch-lifecycle').text()).toContain('2026-10-01');
    expect(wrapper.get('.batch-lifecycle').text()).toContain('仓库发料员');
    expect(wrapper.get('.batch-totals').text()).toContain('只读查看 · 发出与回货在委外总单中办理');
    for (const label of [
      '确认实际发出',
      '确认发出',
      '材料发出',
      '喷塑入库',
      '取消外发单',
      '取消委外总单',
      '重新创建外发单',
      '核对本次提交',
      '查看入库凭证'
    ])
      expect(buttons(wrapper)).not.toContain(label);
    expect(vm.canCancel).toBe(false);
    expect(vm.dialog).toBe('');
    await vm.submitCancel();
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
    expect(localStorage.getItem(key)).toBeNull();
    expect(routing.push).not.toHaveBeenCalled();
  });
  it('批次单回货预览404时沿普通详情读取', async () => {
    vi.mocked(receiptApi.fetchTubeReceiptPreview).mockRejectedValue(httpError(404));
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(structuredClone(batch));
    const { wrapper, vm } = await mountPage();
    expect(receiptApi.fetchTubeReceiptPreview).toHaveBeenCalledWith('order-1');
    expect(api.fetchTubeOrder).toHaveBeenCalledWith('order-1');
    expect(vm.readError).toBe('');
    expect(wrapper.find('.batch-lines').exists()).toBe(true);
  });
  it('已结束批次仍能查看附带五金，不把五金作为独立回货项目', async () => {
    vi.mocked(api.fetchTubeOrder).mockResolvedValue({
      ...structuredClone(batch),
      status: 'COMPLETED',
      materials: structuredClone(hardwareMaterials)
    });
    const { wrapper } = await mountPage();
    expect(wrapper.get('.batch-state').text()).toBe('本批回货已登记结束');
    expect(wrapper.get('.batch-materials').text()).toContain('固定螺母');
    expect(wrapper.get('.batch-material-panel').text()).toContain('按所选加工厂随本单一起发出，不单独回货');
  });
  it('原材料支根米在同一只读表，独立规格颜色厚度且不含勾选', async () => {
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(structuredClone(batch));
    const { wrapper } = await mountPage();
    expect(wrapper.find('.batch-material-panel').exists()).toBe(false);
    const info = wrapper.findAll('.batch-facts dd');
    expect(info).toHaveLength(13);
    expect(info.slice(0, 2).map(field => field.text())).toEqual([base.task_number, base.order_number]);
    expect(wrapper.get('header').text()).not.toContain(base.order_number);
    expect(wrapper.findAll('.batch-lines th').map(cell => cell.text())).toEqual([
      '部位',
      '材质',
      '形状',
      '规格',
      '厚度 mm',
      '切割长度 mm',
      '原料颜色',
      '喷塑颜色',
      '加工厂',
      '切割支数 支/根',
      '原材料长度 m/根',
      '已发支数（支）',
      '已扣（根）',
      '已扣（米）',
      '单支面积（㎡）',
      '本行面积（㎡）',
      '计价方式',
      '加工单价',
      '计划金额（元）'
    ]);
    expect(wrapper.find('.batch-lines input').exists()).toBe(false);
    expect(wrapper.find('input[type="checkbox"]').exists()).toBe(false);
    expect(wrapper.text()).not.toContain('结清');
    expect(wrapper.text()).not.toContain('重新加工');
  });
  it.each(['PUBLIC_SEMI', 'METAL'] as const)('%s只按支展示，不带原管材换算或报工依据列', async source => {
    const data = structuredClone(batch);
    data.source_kind = source;
    data.total_stock_quantity = source === 'METAL' ? null : '20';
    data.total_meters = null;
    data.lines[0]!.current_reported_minimum = source === 'METAL' ? '100' : null;
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(data);
    const { wrapper } = await mountPage();
    const headers = wrapper.findAll('.batch-lines th').map(cell => cell.text());
    expect(headers).not.toContain('已扣（根）');
    expect(headers.some(header => header.includes('当前最低报工'))).toBe(false);
    expect(wrapper.text()).toContain(source === 'METAL' ? '未入库半成品' : '未喷塑半成品');
  });
  it('裁片批次按套展示原单明细与辅料，不显示报工依据', async () => {
    const current = structuredClone(batch);
    current.source_kind = 'SEWING';
    current.craft_id = 'embroidery';
    current.craft_name = '刺绣';
    current.materials = [{ ...hardwareMaterials[0]!, name: '织唛' }];
    Object.assign(current.lines[0]!, {
      fabric_material: '涤纶',
      specification: '420×380',
      fabric_specification: '600D',
      fabric_color: '蓝色',
      pieces_per_set: '2',
      completed_craft_name: '车缝完成',
      current_reported_minimum: '60'
    });
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(current);
    const { wrapper } = await mountPage();
    expect(wrapper.get('h1').text()).toBe('裁片外发单');
    expect(wrapper.get('.batch-lines').text()).toContain('已发套数（套）');
    expect(wrapper.get('.batch-lines').text()).toContain('涤纶');
    expect(wrapper.get('.batch-lines').text()).not.toContain('当前最低报工');
    expect(wrapper.get('.batch-lines').text()).not.toContain('切割长度');
    expect(wrapper.text()).toContain('附带辅料');
  });
  it('车间批次详情保留原单价格，历史缺价保留未录入', async () => {
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(structuredClone(batch));
    const { wrapper, vm } = await mountPage();
    expect(wrapper.get('.batch-lines').text()).toContain('0.25');
    expect(wrapper.get('.batch-totals').text()).toContain('计划加工金额 5 元');
    const missing = structuredClone(batch);
    missing.planned_amount = null;
    missing.lines[0]!.unit_price = null;
    missing.lines[0]!.planned_amount = null;
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(missing);
    await vm.loadDetail();
    await flushPromises();
    expect(wrapper.get('.batch-lines').text()).toContain('未录入');
    expect(wrapper.get('.batch-totals').text()).toContain('计划加工金额 未录入 元');
  });
  it('车间按平方米详情显示冻结单支、本行和整单面积及元每平方米', async () => {
    const data = structuredClone(batch);
    data.total_area_sqm = '2.5000';
    data.planned_amount = '6.25';
    Object.assign(data.lines[0]!, {
      price_unit: 'SQUARE_METER',
      unit_area_sqm: '0.1250',
      line_area_sqm: '2.5000',
      unit_price: '2.50',
      planned_amount: '6.25'
    });
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(data);
    const { wrapper } = await mountPage();
    const table = wrapper.get('.batch-lines');
    expect(table.text()).toContain('单支面积（㎡）');
    expect(table.text()).toContain('本行面积（㎡）');
    expect(table.text()).toContain('计价方式');
    expect(table.text()).toContain('按㎡');
    expect(table.text()).toContain('2.5 元/㎡');
    expect(wrapper.get('.batch-totals').text()).toContain('喷塑总面积 2.5 ㎡');
  });
  it('车间混合单逐行显示按支和按平方米，历史未知面积显示横线', async () => {
    const data = structuredClone(batch);
    data.total_area_sqm = null;
    data.lines.push({
      ...structuredClone(data.lines[0]!),
      id: 'line-2',
      component_identity: 'component-2',
      part_name: '后腿管',
      price_unit: 'SQUARE_METER',
      unit_area_sqm: '0.2500',
      line_area_sqm: '2.5000',
      quantity: '10',
      unit_price: '2.00',
      planned_amount: '5.00'
    });
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(data);
    const { wrapper } = await mountPage();
    const text = wrapper.get('.batch-lines').text();
    expect(text).toContain('按支');
    expect(text).toContain('0.25 元/支');
    expect(text).toContain('按㎡');
    expect(text).toContain('2 元/㎡');
    expect(text).toContain('—');
    expect(wrapper.get('.batch-totals').text()).toContain('喷塑总面积 — ㎡');
  });
  it.each(['PROCESSING', 'COMPLETED', 'CANCELLED'])('附带料在%s详情沿已存快照展示投入材料', async status => {
    const data: TubeOrderDetail = {
      ...structuredClone(batch),
      status,
      materials: [
        {
          ...hardwareMaterials[0]!,
          name: auxiliarySnapshot.name,
          unit: auxiliarySnapshot.unit_name,
          material_catalog_id: auxiliarySnapshot.catalog_id,
          material_selection_snapshot: auxiliarySnapshot
        }
      ]
    };
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(data);
    const { wrapper } = await mountPage();
    const table = wrapper.get('.batch-materials');
    expect(table.text()).toContain('保存织带');
    expect(table.text()).toContain('米');
    expect(table.findComponent(ProcessingMaterialDetails).props('materials')).toEqual({
      input_material_selection_snapshot: auxiliarySnapshot
    });
    expect(table.find('.processing-material-trigger').exists()).toBe(true);
  });
  it('附带五金按原单展示加工厂与来源库区，不显示旧绑定部位且保持四位数量精度', async () => {
    vi.mocked(api.fetchTubeOrder).mockResolvedValue({
      ...structuredClone(batch),
      materials: structuredClone(hardwareMaterials)
    });
    const { wrapper } = await mountPage();
    const table = wrapper.get('.batch-materials');
    expect(table.findAll('th').map(cell => cell.text())).toEqual([
      '材料名称',
      '规格',
      '材质',
      '颜色',
      '加工厂',
      '外发数量',
      '单位',
      '来源仓库',
      '来源库区'
    ]);
    expect(table.findAll('tbody td').map(cell => cell.text())).toEqual([
      '固定螺母',
      'M6',
      '碳钢',
      '本色',
      '加工厂甲',
      '12.3456',
      '个',
      '五金仓',
      '五金A区'
    ]);
    expect(table.find('.processing-material-trigger').exists()).toBe(false);
    expect(table.find('input').exists()).toBe(false);
    expect(wrapper.get('.batch-totals').text()).toContain('20 支');
  });
});

describe('委外总单取消与原请求核对', () => {
  it('取消备注可空，原单保留，不再提供重建入口', async () => {
    const { wrapper, vm } = await mountPage();
    vm.cancellationRemark = '   ';
    await vm.submitCancel();
    expect(api.cancelTubeOrder).toHaveBeenCalledWith(
      'order-1',
      { client_request_id: expect.any(String), remark: '' },
      '"order-1:v1"'
    );
    expect(vm.detail?.status).toBe('CANCELLED');
    expect(vm.pending).toBeNull();
    expect(localStorage.getItem(key)).toBeNull();
    expect(ElMessage.success).toHaveBeenCalledWith(
      expect.objectContaining({ message: '委外总单已取消，原单保留，库存未发生变化。' })
    );
    expect(buttons(wrapper)).not.toContain('重新创建外发单');
  });
  it('总单组件发起取消后打开本页取消确认', async () => {
    const { wrapper, vm } = await mountPage();
    wrapper.getComponent({ name: 'TubeOutsourcingPlanDetail' }).vm.$emit('cancel');
    await flushPromises();
    expect(vm.dialog).toBe('cancel');
    expect(wrapper.get('.cancel-confirm').text()).toContain('确认后取消未发生收发的委外总单');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '确认取消')!
      .trigger('click');
    await flushPromises();
    expect(api.cancelTubeOrder).toHaveBeenCalledOnce();
    expect(vm.dialog).toBe('');
  });
  it.each(['uid', 'generation', 'request', 'ready'] as const)(
    '取消在%s边界后迟到成功不应用结果或清记录',
    async boundary => {
      const { vm } = await mountPage();
      let resolve!: (value: TubeOrderDetail) => void;
      vi.mocked(api.cancelTubeOrder).mockImplementationOnce(
        () =>
          new Promise(done => {
            resolve = done;
          })
      );
      const submitting = vm.submitCancel();
      const raw = localStorage.getItem(key)!;
      if (boundary === 'uid') auth.user!.id = 8;
      else if (boundary === 'generation') auth.identityGeneration += 1;
      else if (boundary === 'request') auth.identityRequestGeneration += 1;
      else Object.assign(auth, { identityReady: false });
      resolve(result((JSON.parse(raw) as TubePendingAction).payload.client_request_id));
      await submitting;
      expect(localStorage.getItem(key)).toBe(raw);
      expect(vm.pending).not.toBeNull();
      expect(vm.detail?.status).toBe('PENDING_DISPATCH');
      expect(api.findTubeAction).not.toHaveBeenCalled();
      expect(ElMessage.success).not.toHaveBeenCalled();
      expect(ElMessage.warning).not.toHaveBeenCalled();
    }
  );
  it.each([new AxiosError('超时'), httpError(403), new CanceledError('取消')])(
    '旧取消拒绝或取消不从catch启动原UUID或详情刷新',
    async cause => {
      const { vm } = await mountPage();
      let reject!: (cause: unknown) => void;
      vi.mocked(api.cancelTubeOrder).mockImplementationOnce(
        () =>
          new Promise((_, fail) => {
            reject = fail;
          })
      );
      const submitting = vm.submitCancel();
      const raw = localStorage.getItem(key)!;
      if (cause.code !== 'ERR_CANCELED') auth.identityRequestGeneration += 1;
      reject(cause);
      await submitting;
      expect(localStorage.getItem(key)).toBe(raw);
      expect(api.findTubeAction).not.toHaveBeenCalled();
      expect(api.fetchTubeOrder).toHaveBeenCalledTimes(1);
      expect(ElMessage.warning).not.toHaveBeenCalled();
    }
  );
  it('卸载后迟到取消不清原记录或提示', async () => {
    const { wrapper, vm } = await mountPage();
    let resolve!: (value: TubeOrderDetail) => void;
    vi.mocked(api.cancelTubeOrder).mockImplementationOnce(
      () =>
        new Promise(done => {
          resolve = done;
        })
    );
    const submitting = vm.submitCancel();
    const raw = localStorage.getItem(key)!;
    wrapper.unmount();
    resolve(result((JSON.parse(raw) as TubePendingAction).payload.client_request_id));
    await submitting;
    expect(localStorage.getItem(key)).toBe(raw);
    expect(ElMessage.success).not.toHaveBeenCalled();
  });
  it.each(['', '{broken', '{"payload":{"client_request_id":"unknown"}}'])('unknown历史动作原样隔离：%s', async raw => {
    const unknownKey = 'tube-outsourcing-action:v1:unknown:order-1';
    localStorage.setItem(unknownKey, raw);
    const { wrapper, vm } = await mountPage();
    await vm.submitCancel();
    expect(localStorage.getItem(unknownKey)).toBe(raw);
    expect(localStorage.getItem(key)).toBeNull();
    expect(receiptApi.fetchTubeReceiptPreview).not.toHaveBeenCalled();
    expect(api.fetchTubeOrder).not.toHaveBeenCalled();
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain('身份不明');
  });
  it('未核验身份不访问存储或API且显示原因', async () => {
    Object.assign(auth, { identityReady: false });
    const storage = vi.spyOn(Storage.prototype, 'getItem');
    const { wrapper, vm } = await mountPage();
    await vm.submitCancel();
    expect(storage).not.toHaveBeenCalled();
    expect(receiptApi.fetchTubeReceiptPreview).not.toHaveBeenCalled();
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain('身份尚未核验');
  });
  it('存储不可用时显示原因且不加载或提交', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('存储禁用');
    });
    const { wrapper, vm } = await mountPage();
    await vm.submitCancel();
    expect(api.fetchTubeOrder).not.toHaveBeenCalled();
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain('存储不可用');
  });
  it('保存请求编号失败时显示阻断且不POST', async () => {
    const { vm } = await mountPage();
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('存储禁用');
    });
    await vm.submitCancel();
    expect(vm.storageError).toBe(true);
    expect(vm.pending).toBeNull();
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
  });
  it('清理存储失败保留原请求，不更新为成功状态', async () => {
    const { vm } = await mountPage();
    vi.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {
      throw new Error('存储禁用');
    });
    await vm.submitCancel();
    expect(vm.storageError).toBe(true);
    expect(vm.pending).not.toBeNull();
    expect(localStorage.getItem(key)).not.toBeNull();
    expect(vm.detail?.status).toBe('PENDING_DISPATCH');
    expect(ElMessage.success).not.toHaveBeenCalled();
  });
  it.each(['', '{broken'])('当前账号损坏或空raw保留且不加载API：%s', async raw => {
    localStorage.setItem(key, raw);
    const { vm } = await mountPage();
    await vm.submitCancel();
    expect(localStorage.getItem(key)).toBe(raw);
    expect(vm.storageError).toBe(true);
    expect(api.fetchTubeOrder).not.toHaveBeenCalled();
    expect(receiptApi.fetchTubeReceiptPreview).not.toHaveBeenCalled();
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
  });
  it('独立外发单遗留的发出待核对记录按损坏处理，原样保留且不再核对或重放', async () => {
    const raw = JSON.stringify({
      order_id: 'order-1',
      kind: 'DISPATCH',
      etag: '"order-1:v1"',
      payload: { client_request_id: 'legacy-dispatch', actual_dispatch_date: '2026-09-30' }
    });
    localStorage.setItem(key, raw);
    const { wrapper, vm } = await mountPage();
    expect(vm.storageError).toBe(true);
    expect(vm.pending).toBeNull();
    expect(localStorage.getItem(key)).toBe(raw);
    expect(api.findTubeAction).not.toHaveBeenCalled();
    expect(api.fetchTubeOrder).not.toHaveBeenCalled();
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain('本地待核对记录无法读取');
  });
  it('损坏本地请求记录阻止任何新操作', async () => {
    localStorage.setItem(key, JSON.stringify({ order_id: 'different-order' }));
    const { vm } = await mountPage();
    expect(vm.storageError).toBe(true);
    await vm.submitCancel();
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
    expect(localStorage.getItem(key)).not.toBeNull();
  });
  it('旧原UUID404不在新身份下继续详情GET或POST', async () => {
    const raw = JSON.stringify(cancelRecord('old-uuid'));
    localStorage.setItem(key, raw);
    let reject!: (cause: unknown) => void;
    vi.mocked(api.findTubeAction).mockImplementationOnce(
      () =>
        new Promise((_, fail) => {
          reject = fail;
        })
    );
    await mountPage();
    auth.identityRequestGeneration += 1;
    reject(httpError(404));
    await flushPromises();
    expect(api.fetchTubeOrder).toHaveBeenCalledTimes(1);
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
    expect(localStorage.getItem(key)).toBe(raw);
  });
  it('清理只删除本页原raw，保留另一页面替换记录', async () => {
    const { vm } = await mountPage();
    let resolve!: (value: TubeOrderDetail) => void;
    vi.mocked(api.cancelTubeOrder).mockImplementationOnce(
      () =>
        new Promise(done => {
          resolve = done;
        })
    );
    const submitting = vm.submitCancel();
    const original = localStorage.getItem(key)!;
    const newer = '{"payload":{"client_request_id":"new-page"}}';
    localStorage.setItem(key, newer);
    resolve(result((JSON.parse(original) as TubePendingAction).payload.client_request_id));
    await submitting;
    expect(localStorage.getItem(key)).toBe(newer);
    expect(vm.pending).not.toBeNull();
    expect(vm.storageError).toBe(true);
    expect(ElMessage.success).not.toHaveBeenCalled();
  });
  it('普通同身份核验不改变代次，原取消正常完成', async () => {
    const { vm } = await mountPage();
    let resolve!: (value: TubeOrderDetail) => void;
    vi.mocked(api.cancelTubeOrder).mockImplementationOnce(
      () =>
        new Promise(done => {
          resolve = done;
        })
    );
    const submitting = vm.submitCancel();
    const raw = localStorage.getItem(key)!;
    auth.user = { ...auth.user! };
    resolve(result((JSON.parse(raw) as TubePendingAction).payload.client_request_id));
    await submitting;
    expect(localStorage.getItem(key)).toBeNull();
    expect(ElMessage.success).toHaveBeenCalledTimes(1);
  });
  it('总单取消超时仍提供原请求核对入口，未确认前锁定新操作', async () => {
    vi.mocked(api.cancelTubeOrder).mockRejectedValueOnce(new AxiosError('超时'));
    const { wrapper, vm } = await mountPage();
    await vm.submitCancel();
    await flushPromises();
    expect(vm.pending?.kind).toBe('CANCEL');
    expect(buttons(wrapper)).toContain('核对本次提交');
    expect(wrapper.getComponent({ name: 'TubeOutsourcingPlanDetail' }).props('blocked')).toBe(true);
    const original = JSON.parse(JSON.stringify(vm.pending)) as TubePendingAction;
    await vm.recoverPending(true);
    expect(api.cancelTubeOrder).toHaveBeenLastCalledWith('order-1', original.payload, original.etag);
  });
  it.each([403, 404])('首次同身份可信%s拒绝保留既有清理语义', async status => {
    const { vm } = await mountPage();
    vi.mocked(api.cancelTubeOrder).mockRejectedValueOnce(httpError(status));
    await vm.submitCancel();
    expect(vm.pending).toBeNull();
    expect(localStorage.getItem(key)).toBeNull();
    expect(api.findTubeAction).not.toHaveBeenCalled();
    expect(api.fetchTubeOrder).toHaveBeenCalledTimes(2);
  });
  it.each([400, 409, 412])('取消明确拒绝%s时刷新真实版本并提示原因', async status => {
    const { vm } = await mountPage();
    vi.mocked(api.cancelTubeOrder).mockRejectedValueOnce(httpError(status));
    await vm.submitCancel();
    expect(vm.pending).toBeNull();
    expect(localStorage.getItem(key)).toBeNull();
    expect(vm.detail?.status).toBe('PENDING_DISPATCH');
    expect(api.fetchTubeOrder).toHaveBeenCalledTimes(2);
    expect(ElMessage.warning).toHaveBeenCalledWith(expect.objectContaining({ message: `状态 ${status}` }));
  });
  it('超时回查成功不第二次取消，仅按原请求核对', async () => {
    const { vm } = await mountPage();
    vi.mocked(api.cancelTubeOrder).mockImplementationOnce(async (_, payload) => {
      vi.mocked(api.findTubeAction).mockResolvedValue(result(payload.client_request_id));
      throw new AxiosError('超时', 'ECONNABORTED');
    });
    await vm.submitCancel();
    expect(api.cancelTubeOrder).toHaveBeenCalledTimes(1);
    expect(vm.pending).toBeNull();
    expect(vm.detail?.status).toBe('CANCELLED');
  });
  it('超时未知锁定取消，人工确认未登记时只重放原UUID和原内容原版本', async () => {
    const { vm } = await mountPage();
    vi.mocked(api.cancelTubeOrder).mockRejectedValueOnce(new AxiosError('超时', 'ECONNABORTED'));
    await vm.submitCancel();
    const original = JSON.parse(JSON.stringify(vm.pending)) as TubePendingAction;
    expect(vm.canCancel).toBe(false);
    expect(JSON.parse(localStorage.getItem(key)!)).toEqual(original);
    vm.cancellationRemark = '改了备注';
    await vm.submitCancel();
    expect(api.cancelTubeOrder).toHaveBeenCalledTimes(1);
    await vm.recoverPending(true);
    expect(api.cancelTubeOrder).toHaveBeenCalledTimes(2);
    expect(vi.mocked(api.cancelTubeOrder).mock.calls[1]).toEqual(['order-1', original.payload, original.etag]);
    expect(vm.pending).toBeNull();
  });
  it('刷新恢复只查询原UUID，404不自动再次写入', async () => {
    const action = cancelRecord('existing-uuid');
    localStorage.setItem(key, JSON.stringify(action));
    const { vm } = await mountPage();
    expect(api.findTubeAction).toHaveBeenCalledWith('order-1', 'existing-uuid');
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
    expect(vm.pending).toEqual(action);
    expect(vm.canCancel).toBe(false);
  });
  it('核对时原单版本或权限已变不能重放写入', async () => {
    const { vm } = await mountPage();
    vi.mocked(api.cancelTubeOrder).mockRejectedValueOnce(new AxiosError('超时'));
    await vm.submitCancel();
    const changed = structuredClone(planOrder);
    changed.etag = '"order-1:v2"';
    changed.permissions.can_cancel = false;
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(changed);
    await vm.recoverPending(true);
    expect(api.cancelTubeOrder).toHaveBeenCalledTimes(1);
    expect(vm.pending).not.toBeNull();
  });
  it.each(['PROCESSING', 'CANCELLED'])(
    '原请求404但单已%s由其他动作处理，采用真实状态并清理本地不假报原请求成功',
    async status => {
      localStorage.setItem(key, JSON.stringify(cancelRecord('existing-uuid')));
      vi.mocked(api.fetchTubeOrder).mockResolvedValue({ ...structuredClone(planOrder), status, etag: '"order-1:v2"' });
      const { vm } = await mountPage();
      expect(vm.detail?.status).toBe(status);
      expect(vm.pending).toBeNull();
      expect(localStorage.getItem(key)).toBeNull();
      expect(api.cancelTubeOrder).not.toHaveBeenCalled();
      expect(ElMessage.success).not.toHaveBeenCalled();
      expect(ElMessage.warning).toHaveBeenCalledWith(
        expect.objectContaining({ message: expect.stringContaining('已由其他操作处理') })
      );
    }
  );
  it('首次原请求404后单成终态，第二次已查到本人延迟提交，按原请求成功恢复且不重写', async () => {
    localStorage.setItem(key, JSON.stringify(cancelRecord('delayed-uuid')));
    vi.mocked(api.fetchTubeOrder).mockResolvedValue({
      ...structuredClone(planOrder),
      status: 'CANCELLED',
      etag: '"order-1:v2"'
    });
    vi.mocked(api.findTubeAction).mockRejectedValueOnce(httpError(404)).mockResolvedValueOnce(result('delayed-uuid'));
    const { vm } = await mountPage();
    expect(api.findTubeAction).toHaveBeenCalledTimes(2);
    expect(vm.detail?.action?.client_request_id).toBe('delayed-uuid');
    expect(vm.pending).toBeNull();
    expect(localStorage.getItem(key)).toBeNull();
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
    expect(ElMessage.success).toHaveBeenCalled();
    expect(ElMessage.warning).not.toHaveBeenCalledWith(
      expect.objectContaining({ message: expect.stringContaining('已由其他操作处理') })
    );
  });
  it('首次原请求404后单成终态但第二次查询断线，仍保留原请求核对且不重写', async () => {
    const action = cancelRecord('delayed-uuid');
    localStorage.setItem(key, JSON.stringify(action));
    vi.mocked(api.fetchTubeOrder).mockResolvedValue({
      ...structuredClone(planOrder),
      status: 'CANCELLED',
      etag: '"order-1:v2"'
    });
    vi.mocked(api.findTubeAction)
      .mockRejectedValueOnce(httpError(404))
      .mockRejectedValueOnce(new AxiosError('断线', 'ECONNABORTED'));
    const { vm } = await mountPage();
    expect(api.findTubeAction).toHaveBeenCalledTimes(2);
    expect(vm.pending).toEqual(action);
    expect(JSON.parse(localStorage.getItem(key)!)).toEqual(action);
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
    expect(ElMessage.success).not.toHaveBeenCalled();
    expect(vm.canCancel).toBe(false);
  });
  it.each([403, 404])('原请求核对404后详情只读GET失败%s，不能当作POST拒绝清除原记录', async status => {
    const { vm } = await mountPage();
    vi.mocked(api.cancelTubeOrder).mockRejectedValueOnce(new AxiosError('超时'));
    await vm.submitCancel();
    const original = JSON.parse(JSON.stringify(vm.pending)) as TubePendingAction;
    vi.mocked(api.fetchTubeOrder).mockRejectedValue(httpError(status));
    await vm.recoverPending(true);
    expect(api.cancelTubeOrder).toHaveBeenCalledTimes(1);
    expect(vm.pending).toEqual(original);
    expect(JSON.parse(localStorage.getItem(key)!)).toEqual(original);
    expect(vm.canCancel).toBe(false);
    expect(ElMessage.success).not.toHaveBeenCalled();
  });
  it.each([403, 404])('未知原请求重放POST权限或入口拒绝%s，核对仍404时不能遗忘先前在途请求', async status => {
    const { vm } = await mountPage();
    vi.mocked(api.cancelTubeOrder).mockRejectedValueOnce(new AxiosError('超时'));
    await vm.submitCancel();
    const original = JSON.parse(JSON.stringify(vm.pending)) as TubePendingAction;
    vi.mocked(api.cancelTubeOrder).mockRejectedValueOnce(httpError(status));
    await vm.recoverPending(true);
    expect(api.cancelTubeOrder).toHaveBeenCalledTimes(2);
    expect(vm.pending).toEqual(original);
    expect(JSON.parse(localStorage.getItem(key)!)).toEqual(original);
    expect(vm.canCancel).toBe(false);
    expect(ElMessage.success).not.toHaveBeenCalled();
  });
  it('未知原请求重放权限拒绝后原POST迟提交成功，再查原UUID恢复本人结果', async () => {
    const { vm } = await mountPage();
    vi.mocked(api.cancelTubeOrder).mockRejectedValueOnce(new AxiosError('超时'));
    await vm.submitCancel();
    const original = JSON.parse(JSON.stringify(vm.pending)) as TubePendingAction;
    vi.mocked(api.cancelTubeOrder).mockRejectedValueOnce(httpError(403));
    vi.mocked(api.findTubeAction)
      .mockRejectedValueOnce(httpError(404))
      .mockResolvedValueOnce(result(original.payload.client_request_id));
    await vm.recoverPending(true);
    expect(vm.detail?.action?.client_request_id).toBe(original.payload.client_request_id);
    expect(vm.pending).toBeNull();
    expect(localStorage.getItem(key)).toBeNull();
    expect(ElMessage.success).toHaveBeenCalled();
    expect(api.cancelTubeOrder).toHaveBeenCalledTimes(2);
  });
  it('没有操作权限不写入，错误读取不显示可办理详情', async () => {
    vi.mocked(api.fetchTubeOrder).mockResolvedValue({
      ...structuredClone(planOrder),
      permissions: { can_dispatch: false, can_cancel: false }
    });
    const { vm } = await mountPage();
    await vm.submitCancel();
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
    vi.mocked(api.fetchTubeOrder).mockRejectedValue(httpError(403));
    await vm.loadDetail();
    expect(vm.readError).toBe('状态 403');
  });
  it('其他标签页已有原请求时不覆盖、不写入', async () => {
    const { vm } = await mountPage();
    localStorage.setItem(key, 'another-page-pending');
    await vm.submitCancel();
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
    expect(localStorage.getItem(key)).toBe('another-page-pending');
  });
});

describe('仓库从委外管理打开', () => {
  const plan = 'TubeOutsourcingPlanDetail';
  beforeEach(() => {
    routing.route.meta.outsourcingWorkspace = 'warehouse';
  });

  it('总单带仓库范围读取，由总单组件办理发料和入库', async () => {
    const order = structuredClone(planOrder);
    vi.mocked(receiptApi.fetchTubeReceiptPreview).mockResolvedValue({
      order,
      etag: order.etag,
      can_receive: true,
      blockers: [],
      actor_name: '仓管',
      today: '2026-10-01',
      warehouses: [],
      zones: []
    });
    const { wrapper, vm } = await mountPage();
    expect(receiptApi.fetchTubeReceiptPreview).toHaveBeenCalledWith('order-1', true);
    expect(api.fetchTubeOrder).not.toHaveBeenCalled();
    expect(vm.detail).toEqual(order);
    expect(wrapper.getComponent({ name: plan }).props()).toMatchObject({ order, warehouse: true, blocked: false });
  });
  it('链接里的动作参数只交给总单组件，本页不自行打开写入弹窗', async () => {
    routing.route.query = { action: 'dispatch' };
    const { wrapper, vm } = await mountPage();
    expect(wrapper.getComponent({ name: plan }).props('entryAction')).toBe('dispatch');
    expect(vm.dialog).toBe('');
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
  });
  it('批次单带仓库范围读取，只读展示，不显示面积计价、单价和金额', async () => {
    const data = structuredClone(batch);
    data.total_area_sqm = '2.5000';
    Object.assign(data.lines[0]!, {
      price_unit: 'SQUARE_METER',
      unit_area_sqm: '0.1250',
      line_area_sqm: '2.5000',
      unit_price: '2.50',
      planned_amount: '6.25'
    });
    vi.mocked(receiptApi.fetchTubeReceiptPreview).mockRejectedValue(httpError(404));
    vi.mocked(api.fetchTubeOrder).mockResolvedValue(data);
    const { wrapper, vm } = await mountPage();
    expect(api.fetchTubeOrder).toHaveBeenCalledWith('order-1', true);
    expect(vm.readError).toBe('');
    expect(wrapper.findAll('.batch-lines th').map(cell => cell.text())).toEqual([
      '部位',
      '材质',
      '形状',
      '规格',
      '厚度 mm',
      '切割长度 mm',
      '原料颜色',
      '喷塑颜色',
      '加工厂',
      '切割支数 支/根',
      '原材料长度 m/根',
      '已发支数（支）',
      '已扣（根）',
      '已扣（米）'
    ]);
    expect(wrapper.get('.batch-totals').text()).toContain('20 支');
    expect(wrapper.get('.batch-totals').text()).not.toMatch(/喷塑总面积|计划加工金额/);
    for (const label of ['材料发出', '外发入库', '取消委外总单']) expect(buttons(wrapper)).not.toContain(label);
    expect(vm.canCancel).toBe(false);
  });
  it('不能取消车间制单的委外总单', async () => {
    const { wrapper, vm } = await mountPage();
    expect(vm.canCancel).toBe(false);
    wrapper.getComponent({ name: plan }).vm.$emit('cancel');
    await flushPromises();
    await vm.submitCancel();
    expect(vm.dialog).toBe('');
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
  });
  it('恢复原请求时带仓库范围核对，且不重放取消', async () => {
    localStorage.setItem(key, JSON.stringify(cancelRecord('existing-uuid')));
    const { vm } = await mountPage();
    expect(api.fetchTubeOrder).toHaveBeenCalledWith('order-1', true);
    expect(api.findTubeAction).toHaveBeenCalledWith('order-1', 'existing-uuid', true);
    await vm.recoverPending(true);
    expect(api.cancelTubeOrder).not.toHaveBeenCalled();
    expect(vm.pending).not.toBeNull();
  });
  it('返回仓库的委外管理列表', async () => {
    const { wrapper } = await mountPage();
    await wrapper
      .findAll('button')
      .find(button => button.text() === '返回列表')!
      .trigger('click');
    expect(routing.push).toHaveBeenCalledExactlyOnceWith({ name: 'warehouse-outsourcing' });
  });
});
