import { reactive } from 'vue';
import { DOMWrapper, flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import * as groupsApi from '@/api/purchaseGroups';
import * as ordersApi from '@/api/purchaseOrders';
import * as suppliersApi from '@/api/suppliers';
import SupplierCreateDrawer from '@/components/procurement/SupplierCreateDrawer.vue';
import type { PurchaseOrderSource } from '@/types/purchaseOrder';
import { groupSupplierCategory } from './group-lines';
import { setPipePurchaseMeters } from './line-quantity';
import { groupFixture, mountForm, nextButton, options, purchase } from './spec-support';

const state = vi.hoisted(() => ({
  route: {} as Record<string, any>,
  push: vi.fn(),
  replace: vi.fn(),
  permissions: [] as string[],
  draftUserId: 0
}));
vi.mock('vue-router', () => ({
  useRoute: () => state.route,
  onBeforeRouteLeave: vi.fn(),
  onBeforeRouteUpdate: vi.fn(),
  useRouter: () => ({
    push: state.push,
    replace: state.replace
  })
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    initialized: true,
    identityReady: true,
    get user() {
      return { id: state.draftUserId || 'u', is_superuser: false };
    },
    hasPermission: (permission: string) => state.permissions.includes(permission),
    moduleCan: (permission: string) => state.permissions.includes(permission)
  })
}));
vi.mock('@/api/purchaseGroups', async original => ({
  ...(await original<typeof import('@/api/purchaseGroups')>()),
  fetchPurchaseGroups: vi.fn(),
  fetchVersionedPurchaseGroup: vi.fn(),
  createPurchaseGroup: vi.fn(),
  createPurchaseBatch: vi.fn(),
  submitPurchaseSupplierBatch: vi.fn(),
  confirmPurchaseBatchPage: vi.fn()
}));
vi.mock('@/api/purchaseOrders', async original => ({
  ...(await original<typeof import('@/api/purchaseOrders')>()),
  fetchPurchaseOrderOptions: vi.fn(),
  fetchPurchaseOrderSource: vi.fn(),
  fetchSamplePurchaseOrderSource: vi.fn(),
  createPurchaseOrder: vi.fn(),
  fetchVersionedPurchaseOrder: vi.fn()
}));

let wrapper: VueWrapper | undefined;
const openForm = async (mounting?: Parameters<typeof mountForm>[0]) => {
  const mounted = await mountForm(mounting);
  wrapper = mounted.wrapper;
  // 用例会填入不完整的明细来检查校验，这里不限制类型
  return mounted.page as any;
};
beforeAll(() =>
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe = vi.fn();
      unobserve = vi.fn();
      disconnect = vi.fn();
    }
  )
);
afterAll(() => vi.unstubAllGlobals());
beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(groupsApi.submitPurchaseSupplierBatch).mockReset();
  vi.mocked(groupsApi.confirmPurchaseBatchPage).mockReset();
  state.permissions = [
    'procurement.view_purchaseorder',
    'procurement.add_purchaseorder',
    'procurement.change_purchaseorder',
    'procurement.delete_purchaseorder',
    'procurement.submit_purchaseorder'
  ];
  state.route = reactive({
    name: 'purchase-batch-create',
    fullPath: '/purchase-groups/group-1/batches/new',
    params: { groupId: 'group-1', id: 'group-1' },
    query: {}
  });
  vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: groupFixture(), etag: 'parent-v1' });
  vi.mocked(groupsApi.createPurchaseGroup).mockResolvedValue({ data: groupFixture(), etag: 'parent-v1' });
  vi.mocked(groupsApi.createPurchaseBatch).mockResolvedValue({ data: purchase(), etag: 'child-v1' } as never);
  vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue(options() as never);
});
afterEach(() => {
  wrapper?.unmount();
  wrapper = undefined;
  vi.restoreAllMocks();
});

describe('总单与批次页面契约', () => {
  it.each(['无供应商权限', 'procurement.view_supplier', 'procurement.add_supplier'])(
    '批次内建档须同时有查看和新增供应商权限（%s）',
    async permission => {
      if (permission !== '无供应商权限') state.permissions.push(permission);
      await openForm();
      expect(wrapper!.find('[data-testid="purchase-create-supplier"]').exists()).toBe(false);
    }
  );

  it('在批次内创建供应商后，立即按类别搜索选择，保留已经填写的采购行', async () => {
    state.permissions.push('procurement.view_supplier', 'procurement.add_supplier');
    vi.spyOn(suppliersApi, 'fetchSupplierOptions').mockResolvedValue({
      supplier_types: [{ value: 'MATERIAL', label: '原料供应商' }],
      supplier_categories: [{ value: 'AUXILIARY', label: '辅料' }],
      payment_cycles: [],
      next_supplier_number: 'GYS01000'
    });
    const create = vi.spyOn(suppliersApi, 'createSupplier').mockImplementation(
      async payload =>
        ({
          data: { ...payload, id: 'new-supplier', supplier_number: 'GYS01000' },
          etag: 'supplier-v1'
        }) as Awaited<ReturnType<typeof suppliersApi.createSupplier>>
    );
    const vm = await openForm({ attachTo: document.body, stubs: { ElDatePicker: { template: '<div />' } } });
    vm.lines[1].supplier_id = 'supplier-1';
    vm.lines[1].unit_price = '12.3';
    await wrapper!.get('[data-testid="purchase-create-supplier"]').trigger('click');
    await flushPromises();
    const drawer = wrapper!.getComponent(SupplierCreateDrawer);
    const dialog = new DOMWrapper(document.body.querySelector('.supplier-create-drawer')!);
    await dialog.get('input[placeholder="请输入供应商名称"]').setValue('新辅料厂');
    drawer
      .findAllComponents({ name: 'ElSelect' })
      .find(select => select.props('ariaLabel') === '供应商类别')!
      .vm.$emit('update:modelValue', ['AUXILIARY']);
    await dialog
      .findAll('button')
      .find(button => button.text() === '创建供应商')!
      .trigger('click');
    await flushPromises();
    expect(create).toHaveBeenCalledWith(
      expect.objectContaining({ supplier_name: '新辅料厂', supplier_categories: ['AUXILIARY'] })
    );
    expect(wrapper!.findComponent(SupplierCreateDrawer).exists()).toBe(false);
    const field = wrapper!.get('[data-testid="purchase-line-supplier"]');
    await field.get('.el-select__wrapper').trigger('click');
    await field.get('input').setValue('新辅料');
    const match = await vi.waitFor(() => {
      const option = new DOMWrapper(document.body)
        .findAll('[role="option"]')
        .find(item => item.isVisible() && item.text() === '新辅料厂');
      expect(option).toBeDefined();
      return option!;
    });
    await match.trigger('click');
    expect(vm.lines[0].supplier_id).toBe('new-supplier');
    expect(vm.lines[1]).toMatchObject({ supplier_id: 'supplier-1', unit_price: '12.3' });
    vm.bulkSupplierCategory = '辅料';
    expect(vm.bulkSupplierOptions.map((supplier: { id: string }) => supplier.id)).toContain('new-supplier');
    expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled();
  });

  it('头部写明在给哪张生产任务单新增批次，只有一个分区时不弹出分区选择', async () => {
    await openForm();
    expect(wrapper!.get('header').text()).toContain('新增采购批次');
    expect(wrapper!.get('header').text()).toContain('SC-1');
    expect(wrapper!.find('[data-testid="purchase-pick-sections"]').exists()).toBe(false);
    expect(wrapper!.find('[aria-label="选择采购分区"]').exists()).toBe(false);
  });
  it('多 BOM 的采购批次按固定 BOM 分区排列，同品名同规格保留原行顺序', async () => {
    const group = groupFixture();
    group.products = [group.product!, { ...group.product!, product_line_id: 'product-2' }];
    const base = group.progress.lines[0]!;
    const sections = ['五金件', '辅料类', '面料类', '五金件', '塑料件类', '面料类'];
    group.progress.lines = sections.map((section, index) => ({
      ...base,
      id: `group-line-${index + 1}`,
      line_number: index + 1,
      source_snapshot: { ...base.source_snapshot, section_title_snapshot: section, bom_line_id: `line-${index + 1}` }
    }));
    group.progress.line_count = sections.length;
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' });
    const vm = await openForm();
    vm.applySections(null);
    await wrapper!.vm.$nextTick();
    const rows = wrapper!.getComponent({ name: 'ElTable' }).props('data');
    expect(rows.map((line: { purchase_group_line_id: string }) => line.purchase_group_line_id)).toEqual([
      'group-line-1',
      'group-line-4',
      'group-line-5',
      'group-line-2',
      'group-line-3',
      'group-line-6'
    ]);
  });
  it.each(['单款', '多款'])('%s普通采购按分区、品名和规格聚拢，重新读取和保存仍对应各色号原行', async count => {
    const group = groupFixture();
    if (count === '多款') group.products = [group.product!, { ...group.product!, product_line_id: 'product-2' }];
    const base = group.progress.lines[0]!;
    const materials = [
      ['fabric', '面料类', '网布', '粗孔', '黑色'],
      ['57', '辅料类', '包边带', '2.3', '57'],
      ['foam', '辅料类', '珍珠棉', '', '白色'],
      ['mesh', '辅料类', '网布', '粗孔', '黑色'],
      ['wide', '辅料类', '包边带', '3', '红色'],
      ['53', '辅料类', '包边带', '2.3', '53'],
      ['75', '辅料类', '包边带', '2.3', '75'],
      ['wide-blue', '辅料类', '包边带', '3', '蓝色'],
      ['771', '辅料类', '包边带', '2.3', '771'],
      ['16', '辅料类', '包边带', '2.3', '16']
    ] as const;
    group.progress.lines = materials.map(([id, section, name, spec, color], index) => ({
      ...base,
      id,
      line_number: index + 1,
      source_bom_line_id_snapshot: id,
      remaining_purchase_quantity: '100',
      product_line_id_snapshot: count === '多款' && index % 2 ? 'product-2' : 'product-1',
      source_snapshot: {
        ...base.source_snapshot,
        bom_line_id: id,
        source_bom_line_id_snapshot: id,
        bom_id: count === '多款' && index % 2 ? 'bom-2' : 'bom-1',
        product_line_id_snapshot: count === '多款' && index % 2 ? 'product-2' : 'product-1',
        section_title_snapshot: section,
        section_type_snapshot: 'FABRIC',
        part_name_snapshot: name,
        specification_snapshot: '',
        material_attributes_snapshot: {},
        material_selection_snapshot: {
          schema_version: 1,
          catalog_id: id,
          catalog_version: '1',
          category_key: section,
          template_key: { 包边带: 'TAPE', 珍珠棉: 'COTTON', 网布: 'FABRIC' }[name],
          name,
          display_name: name,
          unit_id: 'meter',
          unit_name: '米',
          scope: 'BASE',
          processing_state: 'RAW',
          processing_stage: 'RAW',
          attributes: { specification: spec, color },
          ...(name === '包边带' ? { color_card: '潘通', color_code: color } : {})
        }
      }
    }));
    group.progress.line_count = materials.length;
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' });
    const vm = await openForm();
    vm.applySections(null);
    await wrapper!.vm.$nextTick();
    const orderedIds = () =>
      wrapper!
        .getComponent({ name: 'ElTable' })
        .props('data')
        .map((line: { purchase_group_line_id: string }) => line.purchase_group_line_id);
    const expected = ['57', '53', '75', '771', '16', 'wide', 'wide-blue', 'foam', 'mesh'];
    const withSections = (auxiliary: string[]) =>
      count === '单款' ? ['fabric', ...auxiliary] : [...auxiliary, 'fabric'];
    expect(orderedIds()).toEqual(withSections(expected));

    for (const [id, quantity, price] of [
      ['57', '7', '3.50'],
      ['16', '9', '4.80']
    ]) {
      const line = vm.lines.find((row: { purchase_group_line_id: string }) => row.purchase_group_line_id === id);
      Object.assign(line, {
        supplier_id: 'supplier-1',
        delivery_date: '2099-12-01',
        actual_purchase_quantity: quantity,
        unit_price: price
      });
    }
    const tape = group.progress.lines[1]!;
    const newLine = {
      ...tape,
      id: 'extra',
      line_number: 11,
      source_bom_line_id_snapshot: 'extra',
      source_snapshot: { ...tape.source_snapshot, bom_line_id: 'extra', source_bom_line_id_snapshot: 'extra' }
    };
    const refreshed = {
      ...group,
      progress: { ...group.progress, lines: [...group.progress.lines, newLine], line_count: 11 }
    };
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: refreshed, etag: 'parent-v2' });
    await vm.loadGroup(true);
    expect(orderedIds()).toEqual(
      withSections(['57', '53', '75', '771', '16', 'extra', 'wide', 'wide-blue', 'foam', 'mesh'])
    );
    await vm.createOrder('confirm');
    expect(groupsApi.createPurchaseBatch).toHaveBeenCalledWith(
      'group-1',
      expect.objectContaining({
        lines: [
          expect.objectContaining({
            purchase_group_line_id: '57',
            supplier_id: 'supplier-1',
            delivery_date: '2099-12-01',
            actual_purchase_quantity: '7',
            unit_price: '3.50'
          }),
          expect.objectContaining({
            purchase_group_line_id: '16',
            supplier_id: 'supplier-1',
            delivery_date: '2099-12-01',
            actual_purchase_quantity: '9',
            unit_price: '4.80'
          })
        ]
      }),
      'parent-v2'
    );
  });
  it('多款合并后同品名同规格的面料按首次出现顺序相邻，每种颜色保留自己的需求行', async () => {
    const group = groupFixture();
    group.products = [group.product!, { ...group.product!, product_line_id: 'product-2' }];
    const base = group.progress.lines[0]!;
    const products = [
      ['布料', '300*300D', '宝蓝'],
      ['布料', '210D', '宝蓝'],
      ['布料', '', '白色'],
      ['网布', '210D', '绿色'],
      ['布料', '', '灰色'],
      ['布料', '300*300D', '藏青'],
      ['布料', '210D', '藏青']
    ] as const;
    group.progress.lines = products.map(([name, spec, color], index) => ({
      ...base,
      id: `fabric-${index}`,
      line_number: index + 1,
      required_quantity: String(10 + index),
      source_snapshot: {
        ...base.source_snapshot,
        section_title_snapshot: '面料类',
        section_type_snapshot: 'FABRIC',
        part_name_snapshot: name,
        specification_snapshot: [spec, '1.5'].filter(Boolean).join(' / '),
        material_selection_snapshot: {
          schema_version: 1,
          name,
          catalog_id: name,
          catalog_version: '1',
          category_key: 'FABRIC',
          template_key: 'FABRIC',
          scope: 'BASE',
          processing_state: 'RAW',
          processing_stage: 'RAW',
          unit_id: 'meter',
          unit_name: '米',
          display_name: name,
          attributes: { fabric_spec: spec, color, width: '1.5' }
        }
      }
    }));
    const legacy = group.progress.lines[6]!.source_snapshot;
    legacy.material_selection_snapshot = {};
    legacy.material_attributes_snapshot = {
      fields: [
        { key: 'specification', label: '规格', value: '210D' },
        { key: 'fabric_color_name', label: '颜色', value: '藏青' }
      ]
    };
    group.progress.line_count = products.length;
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' });
    const vm = await openForm();
    for (const refresh of [false, true]) {
      if (refresh) await vm.loadGroup(true);
      const rows = wrapper!.getComponent({ name: 'ElTable' }).props('data');
      expect(
        rows.map((row: { purchase_group_line_id: string; material_color: string; required_quantity: string }) => [
          row.purchase_group_line_id,
          row.material_color,
          row.required_quantity
        ])
      ).toEqual([
        ['fabric-0', '宝蓝', '10'],
        ['fabric-5', '藏青', '15'],
        ['fabric-1', '宝蓝', '11'],
        ['fabric-6', '藏青', '16'],
        ['fabric-2', '白色', '12'],
        ['fabric-4', '灰色', '14'],
        ['fabric-3', '绿色', '13']
      ]);
    }
  });
  it.each([
    ['铆钉', '个', '0.00396000', '4.7520', '1,010'],
    ['垫片', '片', '0.00101645', '1.2197', '3,935']
  ])('%s批次保留重量依据并只显示采购单位kg', async (name, unit, unitWeight, requiredWeight, reference) => {
    const group = groupFixture();
    group.progress.lines = [group.progress.lines[0]!];
    group.progress.line_count = 1;
    const line = group.progress.lines[0]!;
    Object.assign(line, { required_quantity: requiredWeight, source_unit_text: 'KG', purchased_quantity: '0' });
    Object.assign(line.source_snapshot, {
      section_title_snapshot: '五金件',
      category_snapshot: '五金件',
      material_snapshot: name,
      part_name_snapshot: name,
      source_unit_text: 'KG',
      suggested_purchase_weight_kg: requiredWeight,
      calculation_snapshot: {
        measurement_kind: 'HARDWARE_WEIGHT',
        hardware_quantity_unit: unit,
        hardware_unit_weight_kg: unitWeight
      }
    });
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' });
    const vm = await openForm();
    const input = wrapper!.get('input[aria-label="实际采购重量（kg）"]');
    expect((input.element as HTMLInputElement).value).toBe(String(Number(requiredWeight)));
    await input.setValue('4');
    vm.lines[0].unit_price = '2';
    await flushPromises();
    expect(wrapper!.text()).toContain('元/kg');
    expect(wrapper!.text()).not.toContain(`约 ${reference} ${unit}（参考）`);
    expect(wrapper!.find('.hardware-quantity-reference').exists()).toBe(false);
    expect(vm.totalAmount).toBe('8.00');
    await vm.createOrder('list');
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines[0]).toMatchObject({
      actual_purchase_quantity: '4',
      actual_purchase_weight_kg: '4',
      unit_price: '2'
    });
  });
  it('首次总单读取失败后保留输入重试仍初始化材料', async () => {
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockRejectedValueOnce({ response: { status: 503 } });
    const vm = await openForm();
    expect(vm.lines).toEqual([]);
    expect(vm.batchConflict).not.toBe('');
    await vm.loadGroup(true);
    expect(vm.lines).toHaveLength(2);
    expect(vm.canWriteLines).toBe(true);
    vm.lines[0].actual_purchase_quantity = '10';
    expect(vm.validateDraft()).toBe('');
  });
  it('初次选项失败通过页面重新加载完成总单初始化', async () => {
    vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockRejectedValueOnce(new Error('options unavailable'));
    const vm = await openForm();
    expect(vm.loadError).not.toBe('');
    expect(groupsApi.fetchVersionedPurchaseGroup).not.toHaveBeenCalled();
    await vm.initializePage();
    expect(vm.loadError).toBe('');
    expect(vm.lines).toHaveLength(2);
  });
  it.each([
    ['100.0000', '40.0000', '60'],
    ['100', '0', '100'],
    ['100', '100', '0'],
    ['100', '150', '0'],
    ['0', '0', '0'],
    ['0.3000', '0.2000', '0.1'],
    ['9007199254740993.0001', '9007199254740993', '0.0001']
  ])('批次剩余按已采购精确扣减 %s - %s，不用入库量', async (required, purchased, expected) => {
    const group = groupFixture();
    Object.assign(group.progress.lines[0]!, {
      required_quantity: required,
      purchased_quantity: purchased,
      accepted_quantity: '0'
    });
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' });
    const vm = await openForm();
    expect(vm.batchRemainingQuantities.get('group-line-1')).toEqual({ primary: expected, detail: '个' });
    expect(vm.lines[0].required_quantity).toBe(required);
    expect(vm.lines[0].actual_purchase_quantity).toBe(expected);
  });
  it('批次缺失或非法数量待核对，不能强转为零', async () => {
    const vm = await openForm();
    const line = vm.group.progress.lines[0];
    for (const value of [null, undefined, '', ' ', '-1', 'abc', '1e2', 20]) {
      Object.assign(line, { required_quantity: '100', purchased_quantity: value });
      expect(vm.batchRemainingQuantities.get(line.id).primary).toBe('待核对');
      Object.assign(line, { required_quantity: value, purchased_quantity: '20' });
      expect(vm.batchRemainingQuantities.get(line.id).primary).toBe('待核对');
    }
  });
  it('首次剩余数量缺失不带入假默认值，用户清空后仍不计入本批', async () => {
    const group = groupFixture();
    group.progress.lines[0]!.purchased_quantity = null;
    group.progress.lines[1]!.purchased_quantity = '40';
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' });
    const vm = await openForm();
    expect(vm.lines[0].actual_purchase_quantity).toBe('');
    expect(vm.lines[1].actual_purchase_quantity).toBe('60');
    expect(vm.selectedLines).toHaveLength(1);
    vm.lines[1].actual_purchase_quantity = '';
    expect(vm.effectivePurchaseQuantity(vm.lines[1])).toBe('');
    expect(vm.selectedLines).toEqual([]);
  });
  it('批次管材剩余只显示采购米数，根数缺失不影响已知米数', async () => {
    const group = groupFixture();
    const line = group.progress.lines[0]!;
    Object.assign(line, {
      required_quantity: '100',
      purchased_quantity: '18',
      purchased_bar_count: '3',
      accepted_quantity: '0',
      source_unit_text: '米'
    });
    Object.assign(line.source_snapshot, {
      section_type_snapshot: 'PROFILE',
      raw_bar_length_m: null,
      suggested_bar_count: 17,
      suggested_purchase_meters: '102'
    });
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' });
    const vm = await openForm();
    expect(wrapper!.get('[data-testid="purchase-line-remaining"]').text()).toBe('84 米');
    expect(vm.lines[0].actual_bar_count).toBe('');
    Object.assign(vm.group.progress.lines[0], { purchased_bar_count: '20', purchased_quantity: '90' });
    await flushPromises();
    expect(wrapper!.get('[data-testid="purchase-line-remaining"]').text()).toBe('12 米');
    for (const value of [null, undefined, '', '-1', '3.5', 'abc']) {
      vm.group.progress.lines[0].purchased_bar_count = value;
      expect(vm.batchRemainingQuantities.get(line.id)).toEqual({ primary: '12 米', detail: '' });
    }
    Object.assign(vm.group.progress.lines[0], { purchased_bar_count: '3', purchased_quantity: null });
    expect(vm.batchRemainingQuantities.get(line.id)).toEqual({ primary: '米数待核对', detail: '' });
    for (const value of [null, undefined, 1.5, Number.MAX_SAFE_INTEGER + 1]) {
      vm.group.progress.lines[0].source_snapshot.suggested_bar_count = value;
      expect(vm.batchRemainingQuantities.get(line.id).primary).toBe('米数待核对');
    }
  });
  it('刷新缺少原材料行时剩余显示待核对，不回退旧建议或清理手填', async () => {
    const vm = await openForm();
    vm.lines[0].actual_purchase_quantity = '12';
    const refreshed = groupFixture();
    refreshed.progress.lines = [];
    refreshed.progress.line_count = 0;
    refreshed.progress.status = 'UNKNOWN';
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: refreshed, etag: 'parent-v2' });
    await vm.loadGroup(true);
    await flushPromises();
    expect(wrapper!.get('[data-testid="purchase-line-remaining"]').text()).toBe('待核对');
    expect(vm.lines).toHaveLength(2);
    expect(vm.lines[0].actual_purchase_quantity).toBe('12');
  });
  it('非批次生产采购仍显示建议采购量及原始数量', async () => {
    state.route.name = 'purchase-order-create-details';
    const vm = await openForm();
    vm.applySource({
      can_create: true,
      selected_bom_id: 'bom-1',
      bom_options: [],
      blockers: [],
      preview_lines: [],
      lines: [
        {
          bom_line_id: 'line-1',
          section_type: 'ACCESSORY',
          category: '辅料',
          part_name: '辅料',
          material: '辅料',
          raw_material: '辅料',
          required_quantity: '100.0000',
          source_quantity_text: '100',
          source_unit_text: '个',
          quantity_parse_status: 'READY'
        }
      ]
    } as unknown as PurchaseOrderSource);
    await flushPromises();
    const headers = wrapper!.findAll('.el-table__header th').map(cell => cell.text());
    expect(headers).toContain('建议采购量');
    expect(headers).not.toContain('剩余采购量');
    expect(wrapper!.get('[data-testid="purchase-line-remaining"]').text()).toBe('100个');
    expect(vm.effectivePurchaseQuantity(vm.lines[0])).toBe('100');
  });
  it('剩余为零仍显示整行，超量补料自动计入且不读取最新BOM', async () => {
    const vm = await openForm();
    expect(vm.lines.every((line: any) => line.actual_purchase_quantity === '0' && line.actual_bar_count === '')).toBe(
      true
    );
    expect(vm.selectedLines).toEqual([]);
    const headers = wrapper!.findAll('.el-table__header th').map(cell => cell.text());
    expect(headers).toContain('实际采购数量');
    expect(headers).toContain('剩余采购量');
    expect(headers).not.toContain('建议采购量');
    expect(headers).not.toContain('选择');
    expect(wrapper!.findAll('[data-testid="purchase-line-remaining"]').map(cell => cell.text())).toEqual([
      '0个',
      '0个'
    ]);
    expect(vm.lines[0].required_quantity).toBe('100.0000');
    expect(wrapper!.get('[data-testid="purchase-line-quantity"] input').attributes('disabled')).toBeUndefined();
    expect(wrapper!.find('input[type="checkbox"]').exists()).toBe(false);
    vm.lines[0].actual_purchase_quantity = '150.1234';
    expect(wrapper!.text()).not.toMatch(/本批采购\s*\d+\s*\/\s*\d+\s*项材料/);
    const batchType = wrapper!.get('[data-testid="purchase-batch-type"]').getComponent({ name: 'ElSelect' });
    expect(batchType.props('modelValue')).toBe('NORMAL');
    expect(batchType.findAllComponents({ name: 'ElOption' }).map(option => option.props('label'))).toEqual([
      '正常采购',
      '补料'
    ]);
    batchType.vm.$emit('update:modelValue', 'SUPPLEMENT');
    await vm.createOrder('list');
    expect(groupsApi.createPurchaseBatch).toHaveBeenCalledWith(
      'group-1',
      expect.objectContaining({
        batch_type: 'SUPPLEMENT',
        lines: [
          expect.objectContaining({ purchase_group_line_id: 'group-line-1', actual_purchase_quantity: '150.1234' })
        ]
      }),
      'parent-v1'
    );
    expect(ordersApi.fetchPurchaseOrderSource).not.toHaveBeenCalled();
    expect(ordersApi.createPurchaseOrder).not.toHaveBeenCalled();
    expect(state.push).toHaveBeenCalledWith({ name: 'purchase-group-detail', params: { id: 'group-1' } });
  });
  it('根数使用冻结每根长度显示和计价，payload只发送根数', async () => {
    const group = groupFixture();
    Object.assign(group.progress.lines[0]!, { purchased_quantity: '18', purchased_bar_count: '3' });
    Object.assign(group.progress.lines[0]!.source_snapshot, {
      section_type_snapshot: 'PROFILE',
      raw_bar_length_m: '6.00',
      suggested_bar_count: 17,
      suggested_purchase_meters: '102.0000'
    });
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' });
    const vm = await openForm();
    expect(vm.lines[0].actual_bar_count).toBe('14');
    expect(vm.effectivePurchaseQuantity(vm.lines[0])).toBe('84.00');
    vm.lines[0].actual_bar_count = '30';
    expect(vm.isPipePurchaseLine(vm.lines[0])).toBe(false);
    expect(wrapper!.find('[aria-label="采购每根长度（米）"]').exists()).toBe(false);
    expect(vm.effectivePurchaseQuantity(vm.lines[0])).toBe('180.00');
    await vm.createOrder('list');
    const input = vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines[0]!;
    expect(input.actual_bar_count).toBe('30');
    expect(input).not.toHaveProperty('raw_bar_length_m');
    expect(input).not.toHaveProperty('actual_purchase_quantity');
  });
  it('失败后内容改变使用新UUID，409保留输入且不自动重试', async () => {
    const vm = await openForm();
    vm.lines[0].actual_purchase_quantity = '150';
    vi.mocked(groupsApi.createPurchaseBatch).mockRejectedValueOnce(new Error('timeout'));
    await vm.createOrder('list');
    const firstId = vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].request_id;
    expect(vm.batchConflict).toContain('提交结果尚未确认');
    vm.lines[0].actual_purchase_quantity = '160';
    vi.mocked(groupsApi.createPurchaseBatch).mockRejectedValueOnce({
      response: { status: 409, data: { error: { message: '请求冲突' } } }
    });
    await vm.createOrder('list');
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[1]![1].request_id).not.toBe(firstId);
    expect(vm.lines[0].actual_purchase_quantity).toBe('160');
    expect(vm.batchConflict).toBe('请求冲突');
    expect(groupsApi.createPurchaseBatch).toHaveBeenCalledTimes(2);
  });
  it('提交中冻结批次控件并拒绝重复提交', async () => {
    const vm = await openForm();
    vm.lines[0].actual_purchase_quantity = '100';
    let resolve: (value: any) => void = () => undefined;
    vi.mocked(groupsApi.createPurchaseBatch).mockReturnValue(
      new Promise(done => {
        resolve = done;
      })
    );
    const pending = vm.createOrder('list');
    await flushPromises();
    expect(vm.saving).toBe(true);
    expect(vm.canWriteLines).toBe(false);
    await vm.createOrder('list');
    expect(groupsApi.createPurchaseBatch).toHaveBeenCalledTimes(1);
    resolve({ data: purchase(), etag: 'child-v1' });
    await pending;
  });
  it('空白/零数量不提交；412后输入和UUID保留，刷新同步剩余再重试', async () => {
    const group = groupFixture();
    group.progress.lines[0]!.purchased_quantity = '40';
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' });
    const vm = await openForm();
    expect(vm.batchRemainingQuantities.get('group-line-1').primary).toBe('60');
    expect(vm.lines[0].actual_purchase_quantity).toBe('60');
    vm.lines[0].actual_purchase_quantity = '';
    await vm.createOrder('list');
    expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled();
    vm.lines[0].actual_purchase_quantity = '0';
    await vm.createOrder('list');
    expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled();
    Object.assign(vm.lines[0], {
      actual_purchase_quantity: '150',
      supplier_id: 'supplier-1',
      delivery_date: '2026-11-20',
      unit_price: '2'
    });
    vm.batchType = 'SUPPLEMENT';
    vi.mocked(groupsApi.createPurchaseBatch).mockRejectedValueOnce({ response: { status: 412 } });
    await vm.createOrder('list');
    const firstId = vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].request_id;
    expect(vm.batchConflict).toContain('输入已保留');
    const refreshed = groupFixture();
    refreshed.progress.lines[0]!.purchased_quantity = '80';
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: refreshed, etag: 'parent-v2' });
    await vm.loadGroup(true);
    expect(vm.lines[0]).toMatchObject({
      required_quantity: '100.0000',
      actual_purchase_quantity: '150',
      supplier_id: 'supplier-1',
      delivery_date: '2026-11-20',
      unit_price: '2'
    });
    expect(vm.batchRemainingQuantities.get('group-line-1').primary).toBe('20');
    expect(vm.batchType).toBe('SUPPLEMENT');
    expect(vm.selectedLines).toHaveLength(1);
    await vm.createOrder('list');
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[1]![1].request_id).toBe(firstId);
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[1]![2]).toBe('parent-v2');
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[1]![1]).toMatchObject({
      batch_type: 'SUPPLEMENT',
      lines: [
        expect.objectContaining({
          actual_purchase_quantity: '150',
          supplier_id: 'supplier-1',
          delivery_date: '2026-11-20'
        })
      ]
    });
  });
  it('同时按正需求与本次正数量计入，金额和计数只用本批行', async () => {
    const vm = await openForm();
    expect(vm.effectivePurchaseQuantity(vm.lines[0])).toBe('0');
    Object.assign(vm.lines[0], { actual_purchase_quantity: '12.5', unit_price: '2', supplier_id: 'supplier-1' });
    Object.assign(vm.lines[1], {
      required_quantity: '0',
      actual_purchase_quantity: '20',
      unit_price: '100',
      supplier_id: 'other'
    });
    expect(vm.selectedLines).toHaveLength(1);
    expect(vm.totalAmount).toBe('25.00');
    expect(vm.selectedSupplierCount).toBe(1);
    await vm.createOrder('list');
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines).toHaveLength(1);
    for (const requirement of ['0', '-1', null]) {
      vm.lines[0].required_quantity = requirement;
      expect(vm.selectedLines).toEqual([]);
    }
  });
  it('从单价后缀关联部件，默认订单套数可修改，再次编辑保留手填值并只计一次价格', async () => {
    const vm = await openForm({ attachTo: document.body });
    Object.assign(vm.lines[0], { part_name: '螺钉', actual_purchase_quantity: '3200' });
    Object.assign(vm.lines[1], { part_name: '左铁件', actual_purchase_quantity: '1600', source_unit_text: '片' });
    await wrapper!.get('[aria-label="单价计价方式"]').trigger('click');
    const bySet = await vi.waitFor(() => new DOMWrapper(document.body).get('[data-testid="purchase-pricing-by-set"]'));
    await bySet.trigger('click');
    await flushPromises();
    const dialog = new DOMWrapper(document.querySelector('.set-form')!.closest('.el-dialog')!);
    expect(dialog.get<HTMLInputElement>('input[aria-label="采购套数"]').element.value).toBe('240');
    await dialog.get('input[aria-label="搜索本单部件"]').setValue('左铁件');
    await dialog.get('.materials input[type=checkbox]').setValue(true);
    await dialog.get('input[aria-label="采购套数"]').setValue('1600');
    await dialog.get('input[aria-label="每套单价"]').setValue('5');
    await dialog.get('.footer .el-button--primary').trigger('click');
    await flushPromises();
    expect(vm.totalAmount).toBe('8,000.00');
    expect(vm.lineAmount(vm.lines[1])).toBe('—');
    expect(wrapper!.text()).toContain('已含套价');
    await wrapper!.get('.set-price-link').trigger('click');
    await flushPromises();
    const reopened = new DOMWrapper(document.querySelector('.set-form')!);
    expect(reopened.get<HTMLInputElement>('input[aria-label="采购套数"]').element.value).toBe('1600');
    await vm.createOrder('list');
    const payload = vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1];
    const pricing = { anchor_id: vm.lines[0].purchase_group_line_id, quantity: 1600, unit_price: '5' };
    expect(payload.lines).toMatchObject([
      { actual_purchase_quantity: '3200', unit_price: null, set_pricing: pricing },
      { actual_purchase_quantity: '1600', unit_price: null, set_pricing: pricing }
    ]);
  });
  it.each([
    ['120', '360'],
    [null, ''],
    ['0.25', ''],
    ['99999999999999', '']
  ])('合并采购按所选产品的订单数量合计，第二款数量 %s 时默认 %s', async (quantity, expected) => {
    const group = groupFixture();
    group.products = [group.product!, { ...group.product!, product_line_id: 'product-2', order_quantity: quantity }];
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' });
    const vm = await openForm();
    vm.editingSetId = 'group-line-1';
    await flushPromises();
    expect(wrapper!.getComponent({ name: 'PurchaseSetPricingDialog' }).props('defaultQuantity')).toBe(expected);
  });
  it('普通行明确填零价才跳过，空单价仍可保存为草稿', async () => {
    const vm = await openForm();
    Object.assign(vm.lines[0], { actual_purchase_quantity: '3200', unit_price: '0.0000' });
    Object.assign(vm.lines[1], { actual_purchase_quantity: '1600', unit_price: '' });
    await vm.createOrder('list');
    const payload = vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1];
    expect(payload.lines).toEqual([
      expect.objectContaining({ purchase_group_line_id: vm.lines[1].purchase_group_line_id, unit_price: null })
    ]);
  });
  it('重读需求保留其他输入，原套餐发起行改外供后不自动用另一行套数计价', async () => {
    const vm = await openForm();
    const pricing = { anchor_id: vm.lines[0].purchase_group_line_id, quantity: 17, unit_price: '5' };
    Object.assign(vm.lines[0], { actual_purchase_quantity: '34', set_pricing: pricing });
    Object.assign(vm.lines[1], { actual_purchase_quantity: '17', set_pricing: pricing, supplier_id: 'supplier-1' });
    const remaining = groupFixture();
    remaining.progress.external_supply_line_ids = [vm.lines[0].purchase_group_line_id];
    remaining.progress.lines.splice(0, 1);
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: remaining, etag: 'parent-v2' });
    await vm.loadGroup(true);
    expect(vm.lines).toHaveLength(1);
    expect(vm.lines[0]).toMatchObject({
      purchase_group_line_id: remaining.progress.lines[0]!.id,
      actual_purchase_quantity: '17',
      supplier_id: 'supplier-1',
      set_pricing: null,
      unit_price: ''
    });
  });
  it.each(['-1', 'abc', '1e3', '1.00001'])('其他行填写非法数量%s时不能静默跳过', async quantity => {
    const vm = await openForm();
    vm.lines[0].actual_purchase_quantity = '10';
    vm.lines[1].actual_purchase_quantity = quantity;
    expect(vm.validateDraft()).toContain('第 2 行实际采购数量');
    await vm.createOrder('list');
    expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled();
  });
  it('管材非整倍米数拒绝，零米不提交；已完成总单仍可超量补批', async () => {
    const group = groupFixture();
    group.progress.status = 'COMPLETED';
    Object.assign(group.progress.lines[0]!.source_snapshot, {
      section_type_snapshot: 'PROFILE',
      raw_bar_length_m: '6.00',
      suggested_bar_count: 17
    });
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' });
    const vm = await openForm();
    setPipePurchaseMeters(vm.lines[0], '1.5');
    expect(vm.validateDraft()).toContain('每根长度的整数倍');
    setPipePurchaseMeters(vm.lines[0], '0');
    expect(vm.selectedLines).toEqual([]);
    setPipePurchaseMeters(vm.lines[0], '180');
    await vm.createOrder('list');
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines[0]!.actual_bar_count).toBe('30');
  });
  it('正数量缺单价可保存草稿，确认采购只计入有正数量和正单价的材料', async () => {
    const vm = await openForm();
    vm.lines[1].actual_purchase_quantity = '10';
    expect(vm.selectedLines).toHaveLength(1);
    expect(vm.validateDraft()).toBe('');
    expect(vm.validateConfirmation()).toContain('本批暂无采购材料');
    await vm.createOrder('confirm');
    expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled();
    await vm.createOrder('list');
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines[0]).toMatchObject({
      purchase_group_line_id: 'group-line-2',
      actual_purchase_quantity: '10',
      supplier_id: null,
      delivery_date: null,
      unit_price: null
    });
    Object.assign(vm.lines[0], { actual_purchase_quantity: '12', unit_price: '2' });
    expect(vm.validateConfirmation()).toContain('供应商、采购交期');
    Object.assign(vm.lines[0], { supplier_id: 'supplier-1', delivery_date: '2099-12-05' });
    await vm.createOrder('confirm');
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[1]![1].lines).toEqual([
      expect.objectContaining({
        purchase_group_line_id: 'group-line-1',
        actual_purchase_quantity: '12',
        unit_price: '2'
      })
    ]);
    expect(state.push).toHaveBeenLastCalledWith({ name: 'purchase-order-confirm', params: { id: 'batch-1' } });
  });

  it('按供应商保存待确认明细只更新这家供应商的行，其他已填内容保留', async () => {
    state.route.query.batch_session_id = '7302e9cf-b54a-4dbf-a947-5078253ef045';
    state.permissions.push('access_control.generate_purchasesheets', 'procurement.view_supplierpurchasesheet');
    const original = groupFixture();
    for (const line of original.progress.lines)
      Object.assign(line.source_snapshot, {
        section_type_snapshot: 'FABRIC',
        section_title_snapshot: '面料类',
        part_name_snapshot: '布料',
        material_snapshot: 'PU',
        material_attributes_snapshot: {
          fields: [
            { key: 'specification', label: '规格', value: '210D' },
            { key: 'fabric_color_name', label: '颜色', value: '深蓝' }
          ]
        }
      });
    original.batch_page = { current_batch_number: null, next_batch_number: 2, submitted_line_ids: [] };
    original.progress.lines.push({ ...original.progress.lines[0]!, id: 'other-line', line_number: 3 });
    original.progress.lines.push({ ...original.progress.lines[0]!, id: 'unpriced-line', line_number: 4 });
    const updated = {
      ...original,
      progress: {
        ...original.progress,
        lines: original.progress.lines.map((row, index) => ({
          ...row,
          remaining_purchase_quantity: ['0.0000', '40.0000', '100.0000', '100.0000'][index]!
        }))
      }
    };
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: original, etag: 'parent-v1' });
    vi.mocked(groupsApi.submitPurchaseSupplierBatch).mockResolvedValue({
      data: { order_id: 'confirmed-batch', batch_number: 2, group: updated },
      etag: 'parent-v2'
    });
    const supplierOptions = options();
    supplierOptions.suppliers.push({
      id: 'supplier-2',
      supplier_number: 'S2',
      supplier_name: '其他供应商',
      supplier_categories: ['AUXILIARY']
    });
    vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue(supplierOptions as never);
    const vm = await openForm();
    expect(wrapper!.get('header').text()).toContain('第 2 批');
    const filled = { supplier_id: 'supplier-1', unit_price: '2', delivery_date: '2026-12-05' };
    const lineById = (id: string) =>
      vm.lines.find((line: { purchase_group_line_id: string }) => line.purchase_group_line_id === id);
    Object.assign(lineById('group-line-1'), filled, { actual_purchase_quantity: '100' });
    Object.assign(lineById('group-line-2'), filled, { actual_purchase_quantity: '60' });
    const otherInput = {
      supplier_id: 'supplier-2',
      actual_purchase_quantity: '150.125',
      unit_price: '3.5',
      delivery_date: ''
    };
    Object.assign(lineById('other-line'), otherInput);
    const unpricedInput = {
      supplier_id: 'supplier-1',
      actual_purchase_quantity: '10',
      unit_price: '',
      delivery_date: ''
    };
    Object.assign(lineById('unpriced-line'), unpricedInput);
    expect(vm.supplierBatchOptions).toEqual([
      { id: 'supplier-1', name: '供应商', count: 3 },
      { id: 'supplier-2', name: '其他供应商', count: 1 }
    ]);
    vm.openSupplierBatchReview('supplier-1');
    await flushPromises();
    const dialog = new DOMWrapper(document.body).get('[role="dialog"][aria-label="保存供应商采购"]');
    expect(dialog.findAll('th').map(cell => cell.text())).toEqual([
      '品名',
      '规格',
      '颜色',
      '采购数量',
      '单价',
      '采购交期'
    ]);
    expect(dialog.findAll('tbody tr')).toHaveLength(3);
    expect(
      dialog
        .get('tbody tr')
        .findAll('td')
        .slice(0, 3)
        .map(cell => cell.text())
    ).toEqual(['布料 + PU', '210D', '深蓝']);
    expect(dialog.get('tbody tr input').element).toHaveProperty('value', '2');
    await vm.confirmSupplierBatch();
    expect(groupsApi.submitPurchaseSupplierBatch).toHaveBeenCalledExactlyOnceWith(
      'group-1',
      expect.objectContaining({
        batch_session_id: '7302e9cf-b54a-4dbf-a947-5078253ef045',
        save_as_draft: true,
        lines: [
          expect.objectContaining({ purchase_group_line_id: 'group-line-1', actual_purchase_quantity: '100' }),
          expect.objectContaining({ purchase_group_line_id: 'group-line-2', actual_purchase_quantity: '60' })
        ]
      }),
      'parent-v1'
    );
    expect(vm.lines.map((row: any) => row.purchase_group_line_id)).toEqual([
      'group-line-2',
      'other-line',
      'unpriced-line'
    ]);
    expect(vm.lines[0]).toMatchObject({ ...filled, actual_purchase_quantity: '40', unit_price: '' });
    expect(vm.lines[1]).toMatchObject(otherInput);
    expect(vm.lines[2]).toMatchObject(unpricedInput);
    expect(vm.groupEtag).toBe('parent-v2');
    expect(state.push).not.toHaveBeenCalled();
    expect(wrapper!.text()).toContain('待统一确认');
    expect(groupsApi.confirmPurchaseBatchPage).not.toHaveBeenCalled();

    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: updated, etag: 'parent-v2' });
    await vm.loadGroup(true);
    expect(vm.lines.map((row: any) => row.purchase_group_line_id)).toEqual([
      'group-line-2',
      'other-line',
      'unpriced-line'
    ]);
    expect(vm.lines[1]).toMatchObject(otherInput);
    expect(vm.lines[2]).toMatchObject(unpricedInput);
  });

  it('按下一步打开本批统一确认，保留分家保存，成功后才打开采购表', async () => {
    const session = '7302e9cf-b54a-4dbf-a947-5078253ef045';
    state.route.query.batch_session_id = session;
    state.permissions.push('access_control.generate_purchasesheets', 'procurement.view_supplierpurchasesheet');
    const group = groupFixture();
    group.batch_page = {
      current_batch_number: 2,
      next_batch_number: 3,
      submitted_line_ids: ['group-line-1'],
      draft_orders: [
        { id: 'draft-a', order_number: 'CG-1', suppliers: ['甲厂'], line_count: 1, total_amount: '80.0000' },
        { id: 'draft-b', order_number: 'CG-2', suppliers: ['乙厂'], line_count: 2, total_amount: '100.0000' }
      ]
    };
    group.progress.lines[0]!.remaining_purchase_quantity = '40';
    group.progress.lines[1]!.remaining_purchase_quantity = '90';
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v2' });
    vi.mocked(groupsApi.confirmPurchaseBatchPage)
      .mockRejectedValueOnce(new Error('timeout'))
      .mockResolvedValue({
        data: { ...group, batch_page: { ...group.batch_page, draft_orders: [] } },
        etag: 'parent-v3'
      });
    const vm = await openForm();
    Object.assign(vm.lines[1], {
      supplier_id: 'supplier-1',
      delivery_date: '2099-12-05',
      unit_price: '3',
      actual_purchase_quantity: '20'
    });

    await nextButton(wrapper!).trigger('click');
    const dialog = new DOMWrapper(document.body).get('[role="dialog"][aria-label="确认采购"]');
    expect(dialog.text()).toContain('甲厂');
    expect(dialog.text()).toContain('乙厂');
    expect(dialog.text()).toContain('本页填写');
    expect(groupsApi.confirmPurchaseBatchPage).not.toHaveBeenCalled();
    await vm.confirmSavedSupplierOrders();
    expect(dialog.text()).toContain('确认结果尚未收到');
    expect(state.push).not.toHaveBeenCalled();
    expect(groupsApi.confirmPurchaseBatchPage).toHaveBeenCalledExactlyOnceWith(
      'group-1',
      {
        batch_session_id: session,
        additional: expect.objectContaining({
          request_id: expect.any(String),
          lines: [expect.objectContaining({ purchase_group_line_id: 'group-line-2', unit_price: '3' })]
        })
      },
      'parent-v2'
    );
    await vm.confirmSavedSupplierOrders();
    expect(vi.mocked(groupsApi.confirmPurchaseBatchPage).mock.calls[1]).toEqual(
      vi.mocked(groupsApi.confirmPurchaseBatchPage).mock.calls[0]
    );
    expect(state.push).toHaveBeenLastCalledWith({
      name: 'supplier-purchase-sheets',
      query: { purchase_group_id: 'group-1' }
    });
  });

  it('没有分家保存的草稿时，填完直接弹窗按供应商核对，确认后不经过确认页', async () => {
    const session = '7302e9cf-b54a-4dbf-a947-5078253ef045';
    state.route.query.batch_session_id = session;
    state.permissions.push('access_control.generate_purchasesheets', 'procurement.view_supplierpurchasesheet');
    vi.mocked(groupsApi.confirmPurchaseBatchPage).mockResolvedValue({ data: groupFixture(), etag: 'parent-v2' });
    const vm = await openForm();
    await vm.confirmPurchase();
    expect(vm.finalBatchReview).toBeNull();
    Object.assign(vm.lines[1], {
      supplier_id: 'supplier-1',
      delivery_date: '2099-12-05',
      unit_price: '3',
      actual_purchase_quantity: '20'
    });
    await nextButton(wrapper!).trigger('click');
    expect(vm.finalBatchReview.additionalSummary).toEqual([
      expect.objectContaining({ supplierId: 'supplier-1', count: 1, amount: '60.00' })
    ]);
    const dialog = new DOMWrapper(document.body).get('[role="dialog"][aria-label="确认采购"]');
    expect(dialog.get('[data-testid="review-total"]').text()).toBe('¥ 60.00');
    expect(dialog.get('[data-testid="review-skipped"]').text()).toContain(`${vm.lines.length - 1} 项`);
    expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled();
    await vm.confirmSavedSupplierOrders();
    expect(groupsApi.createPurchaseBatch).not.toHaveBeenCalled();
    expect(groupsApi.confirmPurchaseBatchPage).toHaveBeenCalledExactlyOnceWith(
      'group-1',
      { batch_session_id: session, additional: expect.objectContaining({ request_id: expect.any(String) }) },
      'parent-v1'
    );
    expect(state.push).toHaveBeenLastCalledWith({
      name: 'supplier-purchase-sheets',
      query: { purchase_group_id: 'group-1' }
    });
  });

  it('刷新后显示先前分配的批次号和剩余材料，重新进入用下一批', async () => {
    state.route.query.batch_session_id = '7302e9cf-b54a-4dbf-a947-5078253ef045';
    const group = groupFixture();
    group.progress.lines[0]!.remaining_purchase_quantity = '0.0000';
    group.progress.lines[1]!.remaining_purchase_quantity = '40.0000';
    group.batch_page = {
      current_batch_number: 2,
      next_batch_number: 4,
      submitted_line_ids: ['group-line-1', 'group-line-2']
    };
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v3' });
    const vm = await openForm();
    expect(groupsApi.fetchVersionedPurchaseGroup).toHaveBeenCalledWith(
      'group-1',
      '7302e9cf-b54a-4dbf-a947-5078253ef045'
    );
    expect(wrapper!.get('header').text()).toContain('第 2 批');
    expect(vm.lines.map((line: any) => [line.purchase_group_line_id, line.actual_purchase_quantity])).toEqual([
      ['group-line-2', '40']
    ]);

    state.route.query.batch_session_id = 'b934975a-7f54-4306-bb76-7352194cf47d';
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({
      data: { ...group, batch_page: { current_batch_number: null, next_batch_number: 4, submitted_line_ids: [] } },
      etag: 'parent-v3'
    });
    state.route.fullPath += `?batch_session_id=${state.route.query.batch_session_id}`;
    await flushPromises();
    expect(groupsApi.fetchVersionedPurchaseGroup).toHaveBeenLastCalledWith(
      'group-1',
      state.route.query.batch_session_id
    );
    expect(wrapper!.get('header').text()).toContain('第 4 批');
  });

  it('单价和交期可在弹窗补填，取消不写入，结果未确认时沿用同一批次请求重试', async () => {
    state.permissions.push('access_control.generate_purchasesheets');
    const vm = await openForm();
    Object.assign(vm.lines[0], {
      supplier_id: 'supplier-1',
      actual_purchase_quantity: '25',
      unit_price: '',
      delivery_date: ''
    });
    vm.openSupplierBatchReview('supplier-1');
    expect(vm.supplierBatchReview.lines).toHaveLength(1);
    await vm.confirmSupplierBatch();
    expect(vm.supplierBatchReview.error).toContain('本批暂无采购材料');
    vm.supplierBatchReview.lines[0].unit_price = '2';
    await vm.confirmSupplierBatch();
    expect(vm.supplierBatchReview.error).toContain('采购交期');
    expect(groupsApi.submitPurchaseSupplierBatch).not.toHaveBeenCalled();
    vm.supplierBatchReview = null;
    expect(vm.lines[0]).toMatchObject({ actual_purchase_quantity: '25', unit_price: '', delivery_date: '' });
    vm.openSupplierBatchReview('supplier-1');
    Object.assign(vm.supplierBatchReview.lines[0], { unit_price: '2', delivery_date: '2026-12-05' });
    const updated = groupFixture();
    updated.progress.lines[0]!.remaining_purchase_quantity = '0.0000';
    vi.mocked(groupsApi.submitPurchaseSupplierBatch)
      .mockRejectedValueOnce(new Error('timeout'))
      .mockResolvedValue({ data: { order_id: 'confirmed-batch', batch_number: 2, group: updated }, etag: 'parent-v2' });
    await vm.confirmSupplierBatch();
    expect(vi.mocked(groupsApi.submitPurchaseSupplierBatch).mock.calls[0]?.[1].lines).toEqual([
      expect.objectContaining({ unit_price: '2', delivery_date: '2026-12-05' })
    ]);
    expect(vm.lines[0]).toMatchObject({ unit_price: '2', delivery_date: '2026-12-05' });
    expect(vm.lines).toHaveLength(2);
    expect(vm.canWriteLines).toBe(false);
    expect(vm.batchConflict).toContain('保存结果尚未确认');
    await vm.submitPendingSupplierBatch();
    expect(vi.mocked(groupsApi.submitPurchaseSupplierBatch).mock.calls[1]).toEqual(
      vi.mocked(groupsApi.submitPurchaseSupplierBatch).mock.calls[0]
    );
    expect(vm.lines.map((row: any) => row.purchase_group_line_id)).toEqual(['group-line-2']);
    expect(vm.canWriteLines).toBe(true);
  });
  it.each([
    ['TUBE', 'TUBE'],
    ['HARDWARE', 'HARDWARE'],
    ['PLASTIC', 'PLASTIC_PART'],
    ['PACKAGING', 'PACKAGING'],
    ['FABRIC', 'FABRIC'],
    ['AUXILIARY', 'AUXILIARY']
  ])('冻结目录类别%s优先于名称关键词', async (category, expected) => {
    const group = groupFixture();
    Object.assign(group.progress.lines[0]!.source_snapshot, {
      material_selection_snapshot: { category_key: category },
      material_snapshot: '塑料五金件',
      category_snapshot: '辅料类'
    });
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' });
    const vm = await openForm();
    expect(vm.lines[0].suggested_supplier_category).toBe(expected);
    expect(ordersApi.fetchPurchaseOrderSource).not.toHaveBeenCalled();
  });
  it('无目录类别的历史行按冻结文本兼容，未知目录类别不猜配', async () => {
    const vm = await openForm();
    const snapshot = groupFixture().progress.lines[0]!.source_snapshot;
    expect(groupSupplierCategory(snapshot)).toBe('AUXILIARY');
    expect(groupSupplierCategory({ ...snapshot, section_type_snapshot: 'PROFILE' })).toBe('TUBE');
    expect(groupSupplierCategory({ ...snapshot, part_name_snapshot: '塑料袋' })).toBe('PACKAGING');
    for (const key of ['FUTURE_CATEGORY', '__proto__']) {
      expect(
        groupSupplierCategory({ ...snapshot, material_selection_snapshot: { category_key: key } } as never)
      ).toBeNull();
    }
    vm.lines[0].suggested_supplier_category = null;
    vm.bulkSupplierCategory = '辅料';
    expect(vm.bulkSupplierOptions).toEqual([]);
    expect(vm.bulkSupplierEmptyText).toContain('尚未对应');
    vm.bulkSupplierCategory = '__all__';
    expect(vm.bulkSupplierOptions).toHaveLength(1);
  });
  it('未填数量也可按分类统一供应商并同步交期，后填数量仅提交该行', async () => {
    const group = groupFixture();
    Object.assign(group.progress.lines[0]!.source_snapshot, {
      category_snapshot: '辅料类',
      material_snapshot: '塑料配件',
      material_selection_snapshot: { category_key: 'AUXILIARY' }
    });
    Object.assign(group.progress.lines[1]!.source_snapshot, {
      category_snapshot: '五金类',
      material_selection_snapshot: { category_key: 'HARDWARE' }
    });
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'parent-v1' });
    const supplierOptions = options();
    supplierOptions.suppliers.push({
      id: 'hardware',
      supplier_number: 'S2',
      supplier_name: '五金供应商',
      supplier_categories: ['HARDWARE']
    });
    vi.mocked(ordersApi.fetchPurchaseOrderOptions).mockResolvedValue(supplierOptions as never);
    const vm = await openForm();
    vm.bulkSupplierCategory = '辅料类';
    await flushPromises();
    expect(vm.bulkSupplierOptions.map((supplier: any) => supplier.id)).toEqual(['supplier-1']);
    expect(
      wrapper!.get('[data-testid="purchase-bulk-supplier"]').getComponent({ name: 'ElSelect' }).props('disabled')
    ).toBe(false);
    vm.applyBulkSupplier('supplier-1');
    vm.applyBulkDeliveryDate('2026-11-20');
    expect(vm.lines.map((line: any) => line.supplier_id)).toEqual(['supplier-1', null]);
    expect(vm.lines.map((line: any) => line.delivery_date)).toEqual(['2026-11-20', '2026-11-20']);
    vm.bulkSupplierCategory = '五金类';
    vm.refreshBulkSupplier();
    expect(vm.bulkSupplierId).toBeNull();
    vm.applyBulkSupplier('hardware');
    expect(vm.lines.map((line: any) => line.supplier_id)).toEqual(['supplier-1', 'hardware']);
    vm.lines[0].actual_purchase_quantity = '10';
    vm.lines[0].unit_price = '2';
    await vm.createOrder('list');
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]![1].lines).toEqual([
      expect.objectContaining({
        supplier_id: 'supplier-1',
        delivery_date: '2026-11-20',
        actual_purchase_quantity: '10'
      })
    ]);
    vm.bulkSupplierCategory = '__all__';
    expect(vm.bulkSupplierOptions).toHaveLength(2);
    vm.applyBulkSupplier('hardware');
    expect(vm.lines.map((line: any) => line.supplier_id)).toEqual(['hardware', 'hardware']);
  });
  it('第二个颜色的零余量管材按来源公斤数带入采购，手工改量和清空仍生效', async () => {
    state.route.name = 'purchase-order-create';
    const vm = await openForm();
    const line = {
      bom_line_id: 'second',
      section_type: 'PROFILE',
      source_unit_text: 'KG',
      suggested_bar_count: 50,
      raw_bar_length_m: '6',
      raw_bar_weight_kg: '2',
      suggested_purchase_weight_kg: '100.0000',
      calculation_snapshot: { purchase_allowance_rule: 'NONE', purchase_allowance_bar_count: 0 }
    };
    vm.applySource({ can_create: true, selected_bom_id: 'bom-2', bom_options: [], blockers: [], lines: [line] });
    expect(vm.buildPayload().lines[0].actual_purchase_quantity).toBe('100.0000');
    vm.lines[0].actual_purchase_quantity = '98';
    expect(vm.buildPayload().lines[0].actual_purchase_quantity).toBe('98');
    vm.lines[0].actual_purchase_quantity = '';
    expect(vm.buildPayload().lines[0].actual_purchase_quantity).toBeNull();
  });
  it('用包含旧单、草稿的服务器剩余量带入新批次，同色名布料显示独立色号', async () => {
    const group = groupFixture();
    const [one, two] = group.progress.lines;
    Object.assign(one!, {
      required_quantity: '2000',
      purchased_quantity: '950',
      planned_purchase_quantity: '1500',
      remaining_purchase_quantity: '500.0000'
    });
    Object.assign(two!, { remaining_purchase_quantity: null });
    for (const [index, line] of group.progress.lines.entries()) {
      Object.assign(line.source_snapshot, {
        section_type_snapshot: 'FABRIC',
        material_attributes_snapshot: {
          fields: [
            { key: 'fabric_color_name', label: '颜色', value: '红色' },
            { key: 'fabric_color_code', label: '色号', value: `R0${index}` }
          ]
        }
      });
    }
    vi.mocked(groupsApi.fetchVersionedPurchaseGroup).mockResolvedValue({ data: group, etag: 'v1' });
    const vm = await openForm();
    expect(vm.lines.map((line: any) => [line.material_color, line.actual_purchase_quantity])).toEqual([
      ['红色 / R00', '500'],
      ['红色 / R01', '']
    ]);
    expect(vm.batchRemainingQuantities.get(one!.id).primary).toBe('500');
    expect(vm.batchRemainingQuantities.get(two!.id).primary).toBe('待核对');
    vm.lines[0].actual_purchase_quantity = '480';
    await vm.createOrder('list');
    expect(vi.mocked(groupsApi.createPurchaseBatch).mock.calls[0]?.[1].lines).toMatchObject([
      { actual_purchase_quantity: '480' }
    ]);
  });
});
