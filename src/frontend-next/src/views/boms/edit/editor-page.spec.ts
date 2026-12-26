import { flushPromises, shallowMount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/boms';
import { fetchProductCatalogSelectionOptions } from '@/api/productCatalog';
import ProductCatalogSelection from '@/components/productCatalog/ProductCatalogSelection.vue';
import StatusTag from '@/components/list/status-tag.vue';
import { editorOf, editorParts } from '@/test/bom-editor';
import InquiryProductDialog from '@/components/inquiries/InquiryProductDialog.vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import BomPrintDocument from '@/components/boms/BomPrintDocument.vue';
import { blankLine } from '../bomEditorHelpers';
import BomEditorView from './index.vue';

const replaceRoute = vi.hoisted(() => vi.fn());
const auth = vi.hoisted(() => ({ editable: true }));
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { bomId: 'b1' } }),
  useRouter: () => ({ push: vi.fn(), replace: replaceRoute })
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    hasPermission: (key: string) => auth.editable || key === 'boms.view_bom',
    moduleCan: () => auth.editable
  })
}));
vi.mock('@/api/bomPurchasing', () => ({ fetchBomPurchaseFlags: vi.fn(() => Promise.resolve({})) }));
vi.mock('@/api/boms', async original => ({
  ...(await original<typeof import('@/api/boms')>()),
  fetchBomForEdit: vi.fn(),
  fetchBomEditorReferenceOptions: vi.fn(async () => ({ component_units: [] })),
  confirmBomProduct: vi.fn()
}));
vi.mock('@/api/productionData', async original => ({
  ...(await original<typeof import('@/api/productionData')>()),
  fetchAllProductionDataRecords: vi.fn().mockResolvedValue([])
}));
vi.mock('@/api/productCatalog', async original => ({
  ...(await original<typeof import('@/api/productCatalog')>()),
  fetchProductCatalogSelectionOptions: vi.fn()
}));

const record = {
  id: 'b1',
  bom_number: 'BOM0000775',
  version_number: 1,
  status: 'PENDING_CONFIRMATION',
  production_task_id: 'task1',
  production_task_number: 'HT26002',
  production_task_product_id: 'line1',
  order_number: 'HT26002',
  product_code_snapshot: 'HTB-007',
  product_number_snapshot: 'HTB-007',
  product_name_snapshot: '三折床-不带棚',
  item_number_snapshot: 'XY-212',
  specification_snapshot: '186*55*24cm',
  product_color_snapshot: '深宝蓝',
  product_unit_name: '张',
  material_snapshot: 'PE',
  product_master_id: 'p1',
  product_color_id: 'color1',
  product_category_id: 'cat1',
  product_unit_id: 'u1',
  product_unit_code_snapshot: 'PCS',
  order_quantity: '1000',
  current_order_quantity: '1001',
  source_quantity: null,
  batch_quantity: null,
  quantity_difference: '1',
  quantity_difference_reason: '',
  quantity_requires_confirmation: true,
  product_information_confirmed: true,
  sections: [],
  configured_field_labels: {},
  is_order_quantity_outdated: false,
  is_order_product_outdated: false
};
const versioned = (overrides = {}) => ({ data: { ...record, ...overrides }, etag: 'v1' });
function open(realCatalog = false) {
  return shallowMount(BomEditorView, {
    attachTo: document.body,
    global: {
      plugins: [ElementPlus],
      renderStubDefaultSlot: true,
      stubs: {
        ...editorParts,
        ...(realCatalog
          ? { InquiryProductDialog: false, ProductCatalogSelection: false, ElSelect: false, ElOption: false }
          : {}),
        BomProductInfoDialog: false,
        BomProductConfirmationDialogs: false,
        ElButton: false,
        ElInput: false,
        ElTableColumn: { template: '<div />' }
      }
    }
  });
}
beforeEach(() => {
  vi.clearAllMocks();
  auth.editable = true;
  vi.mocked(api.fetchBomForEdit).mockResolvedValue(versioned() as never);
  vi.mocked(fetchProductCatalogSelectionOptions).mockResolvedValue({
    categories: [],
    names: [],
    products: [],
    units: []
  });
});

describe('BOM 编辑页页签与核对集成', () => {
  it('已核对的旧 BOM 快照为空时，点击查看可读到每个产品字段', async () => {
    vi.mocked(api.fetchBomForEdit).mockResolvedValue(
      versioned({
        product_selection_snapshot: {},
        product_category_snapshot: '折叠床'
      }) as never
    );
    const wrapper = open(true);
    await flushPromises();
    try {
      await wrapper.get('#bom-product-tab').trigger('click');
      await wrapper
        .findAll('#bom-product-panel button')
        .find(item => item.text() === '查看产品信息')!
        .trigger('click');
      await flushPromises();
      const dialog = wrapper.getComponent(InquiryProductDialog);
      expect(dialog.props('modelValue')).toBe(true);
      const picker = dialog.getComponent(ProductCatalogSelection);
      const displayed = picker.findAll('.el-select__selected-item.el-select__placeholder').map(field => field.text());
      expect(displayed).toEqual([
        '折叠床',
        record.product_name_snapshot,
        record.item_number_snapshot,
        record.specification_snapshot,
        record.product_code_snapshot,
        record.product_unit_name,
        record.product_color_snapshot,
        record.material_snapshot
      ]);
      expect(api.confirmBomProduct).not.toHaveBeenCalled();
    } finally {
      wrapper.unmount();
    }
  });

  it.each([
    ['PENDING_CONFIRMATION', '待确认'],
    ['VERIFIED', '已确认']
  ])('状态 %s 显示为 %s', async (status, label) => {
    vi.mocked(api.fetchBomForEdit).mockResolvedValue(versioned({ status }) as never);
    const wrapper = open();
    await flushPromises();
    try {
      expect(wrapper.getComponent(StatusTag).props('label')).toBe(label);
    } finally {
      wrapper.unmount();
    }
  });
  it.each([
    { batch: '200', unallocated: false, shown: '200', message: '数量一致，无需填写差异原因' },
    { batch: null, unallocated: true, shown: '—', message: '批次未明确分到本款颜色' }
  ])('按本款批次数量显示 $shown 及核对结果', async ({ batch: quantity, unallocated, shown, message }) => {
    vi.mocked(api.fetchBomForEdit).mockResolvedValue(
      versioned({
        order_quantity: '200',
        current_order_quantity: '200',
        quantity_difference: '0',
        batch_quantity: quantity,
        batch_quantity_unallocated: unallocated,
        quantity_requires_confirmation: false
      }) as never
    );
    const wrapper = open();
    await flushPromises();
    try {
      const card = wrapper.get('[aria-label="数量对比与确认"]');
      const batch = card.findAll('dl > div').find(item => item.get('dt').text() === '生产批次数量');
      expect(batch?.get('dd').text()).toBe(shown);
      expect(card.text()).toContain(message);
      expect(card.find('input[placeholder="填写数量差异确认原因"]').exists()).toBe(false);
    } finally {
      wrapper.unmount();
    }
  });
  it('打印保留所有分区和当前未保存输入，不调用保存接口', async () => {
    const print = vi.spyOn(window, 'print').mockImplementation(() => {});
    const wrapper = open();
    await flushPromises();
    try {
      const vm = editorOf<{ sections: Array<{ title: string; lines: Array<{ part_name: string }> }> }>(wrapper);
      vm.sections[0]!.lines.push({ ...blankLine('根'), part_name: '本地未保存部件' });
      await wrapper
        .findAll('button')
        .find(button => button.text() === '预览打印')!
        .trigger('click');
      expect(print).toHaveBeenCalledOnce();
      const document = wrapper.findComponent(BomPrintDocument);
      expect(document.props('sections')).toHaveLength(7);
      expect(document.props('sections')[0].lines[0].part_name).toBe('本地未保存部件');
      expect(api.confirmBomProduct).not.toHaveBeenCalled();
    } finally {
      wrapper.unmount();
      print.mockRestore();
    }
  });
  it('切换页签只切显示内容，保留用料编辑与数量说明且不自动保存', async () => {
    const wrapper = open();
    await flushPromises();
    try {
      const material = wrapper.get('[role="tab"][aria-controls="bom-material-panel"]');
      const product = wrapper.get('[role="tab"][aria-controls="bom-product-panel"]');
      expect(material.attributes('aria-selected')).toBe('true');
      const reason = wrapper.get('input[placeholder="填写数量差异确认原因"]');
      await reason.setValue('本次核对说明');
      const vm = editorOf<{ sections: Array<{ lines: Array<{ component_name: string }> }> }>(wrapper);
      vm.sections[0]!.lines.push({ ...blankLine('根'), component_name: '未保存的床架' });
      await product.trigger('click');
      expect(wrapper.get('#bom-product-panel').isVisible()).toBe(true);
      expect(wrapper.get('#bom-material-panel').isVisible()).toBe(false);
      expect(wrapper.get('#bom-product-panel').text()).toContain('XY-212');
      expect(wrapper.get('#bom-product-panel').find('input').exists()).toBe(false);
      await material.trigger('click');
      expect((reason.element as HTMLInputElement).value).toBe('本次核对说明');
      expect(vm.sections[0]!.lines[0]!.component_name).toBe('未保存的床架');
      expect(api.confirmBomProduct).not.toHaveBeenCalled();
    } finally {
      wrapper.unmount();
    }
  });

  it('取消产品核对直接返回 BOM 列表', async () => {
    vi.mocked(api.fetchBomForEdit).mockResolvedValue(versioned({ product_information_confirmed: false }) as never);
    const wrapper = open();
    await flushPromises();
    try {
      const dialog = wrapper.getComponent(InquiryProductDialog);
      expect(dialog.props('modelValue')).toBe(true);
      dialog.vm.$emit('cancel');
      expect(replaceRoute).toHaveBeenCalledWith({ name: 'boms' });
      expect(api.confirmBomProduct).not.toHaveBeenCalled();
    } finally {
      wrapper.unmount();
    }
  });

  it('核对成功才关闭并进入用料页；服务器旧物料不能覆盖本地草稿', async () => {
    vi.mocked(api.fetchBomForEdit).mockResolvedValue(versioned({ product_information_confirmed: false }) as never);
    const wrapper = open();
    await flushPromises();
    try {
      const dialog = wrapper.findComponent(InquiryProductDialog);
      expect(dialog.props('modelValue')).toBe(true);
      const vm = editorOf<{ sections: Array<{ lines: Array<{ component_name: string }> }> }>(wrapper);
      vm.sections[0]!.lines.push({ component_name: '本地草稿' });
      vi.mocked(api.confirmBomProduct).mockRejectedValueOnce(new Error('保存失败'));
      dialog.vm.$emit('confirm', { item: { product_id: 'p1', product_color_id: 'color1', material: 'PE' } });
      await flushPromises();
      expect(dialog.props('modelValue')).toBe(true);
      expect(dialog.props('saveError')).toContain('保存失败');
      vi.mocked(api.confirmBomProduct).mockResolvedValueOnce(
        versioned({ product_information_confirmed: false }) as never
      );
      dialog.vm.$emit('confirm', { item: { product_id: 'p1', product_color_id: 'color1', material: 'PE' } });
      await flushPromises();
      expect(dialog.props('modelValue')).toBe(true);
      expect(dialog.props('saveError')).toContain('服务器尚未确认');
      vi.mocked(api.confirmBomProduct).mockResolvedValue({ ...versioned(), etag: 'v2' } as never);
      dialog.vm.$emit('confirm', { item: { product_id: 'p1', product_color_id: 'color1', material: 'PE' } });
      await flushPromises();
      expect(dialog.props('modelValue')).toBe(false);
      expect(wrapper.get('[role="tab"][aria-controls="bom-material-panel"]').attributes('aria-selected')).toBe('true');
      expect(vm.sections[0]!.lines[0]!.component_name).toBe('本地草稿');
    } finally {
      wrapper.unmount();
    }
  });

  it('只读用户查看未核对产品时仍能正常关闭信息窗口', async () => {
    auth.editable = false;
    vi.mocked(api.fetchBomForEdit).mockResolvedValue(versioned({ product_information_confirmed: false }) as never);
    const wrapper = open();
    await flushPromises();
    try {
      expect(wrapper.findComponent(InquiryProductDialog).props('modelValue')).toBe(false);
      const readonly = wrapper.findAllComponents(AppWindowDialog).find(dialog => dialog.props('title') === '产品信息')!;
      expect(readonly.props('modelValue')).toBe(true);
      readonly.vm.$emit('update:modelValue', false);
      await flushPromises();
      expect(readonly.props('modelValue')).toBe(false);
    } finally {
      wrapper.unmount();
    }
  });

  it('方向键仅移动页签焦点，激活页签后显示对应内容', async () => {
    const wrapper = open();
    await flushPromises();
    try {
      const product = wrapper.get('#bom-product-tab');
      const material = wrapper.get('[role="tab"][aria-selected="true"]');
      (material.element as HTMLButtonElement).focus();
      await material.trigger('keydown', { key: 'ArrowLeft' });
      expect(document.activeElement).toBe(product.element);
      expect(material.attributes('aria-selected')).toBe('true');
      await product.trigger('click');
      expect(product.attributes('aria-selected')).toBe('true');
      await product.trigger('keydown', { key: 'End' });
      expect(document.activeElement?.textContent).toContain('包材');
    } finally {
      wrapper.unmount();
    }
  });

  it('字典重试重新读取但不重新打开核对窗口', async () => {
    vi.mocked(api.fetchBomForEdit).mockResolvedValue(versioned({ product_information_confirmed: false }) as never);
    vi.mocked(fetchProductCatalogSelectionOptions).mockRejectedValueOnce(new Error('字典失败'));
    const wrapper = open(true);
    await flushPromises();
    try {
      const dialog = wrapper.findComponent(InquiryProductDialog);
      const picker = dialog.getComponent(ProductCatalogSelection);
      expect(picker.get('[role="alert"]').text()).toContain('字典失败');
      await picker.get('[role="alert"] button').trigger('click');
      await flushPromises();
      expect(fetchProductCatalogSelectionOptions).toHaveBeenCalledTimes(2);
      expect(picker.find('[role="alert"]').exists()).toBe(false);
      expect(dialog.props('modelValue')).toBe(true);
      expect(api.fetchBomForEdit).toHaveBeenCalledTimes(1);
    } finally {
      wrapper.unmount();
    }
  });
});
