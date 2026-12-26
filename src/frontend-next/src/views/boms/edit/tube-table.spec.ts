import { createRequire } from 'node:module';
import { type VueWrapper, flushPromises, mount } from '@vue/test-utils';
import type ElementPlus from 'element-plus';
import { ElMessage } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/boms';
import * as catalogApi from '@/api/materialCatalog';
import type { BomLineInput, BomSectionInput } from '@/types/bom';
import { editorOf } from '@/test/bom-editor';
import BomEditorView from './index.vue';

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { bomId: 'b1' } }),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() })
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: () => true, moduleCan: () => true }) }));
vi.mock('@/api/bomPurchasing', () => ({ fetchBomPurchaseFlags: vi.fn(() => Promise.resolve({})) }));
vi.mock('@/api/boms', async original => ({
  ...(await original<typeof import('@/api/boms')>()),
  fetchBomForEdit: vi.fn(),
  previewBomTubeCalculation: vi.fn(),
  previewBomMaterialFlow: vi.fn().mockResolvedValue({}),
  previewBomMaterialSave: vi.fn(),
  saveBomDraft: vi.fn(),
  fetchBomEditorReferenceOptions: vi.fn().mockResolvedValue({ component_units: [] })
}));
vi.mock('@/api/productionData', async original => ({
  ...(await original<typeof import('@/api/productionData')>()),
  fetchAllProductionDataRecords: vi.fn().mockResolvedValue([])
}));
vi.mock('@/api/materialCatalog', async original => ({
  ...(await original<typeof import('@/api/materialCatalog')>()),
  fetchMaterialCatalog: vi.fn(),
  fetchMaterialCatalogOptions: vi.fn(),
  fetchMaterialCatalogs: vi.fn()
}));

const saved = {
  id: 'pipe-1',
  part_name: '椅架前脚管',
  material: '铁',
  specification: '25*15',
  unit: '根',
  tube_shape: '矩形管',
  tube_diameter: '25*15',
  tube_thickness: '1.5',
  tube_coating_color: '',
  length_value: '500',
  unit_consumption: '2',
  tube_cut_piece_count: '6',
  purchase_allowance_mode: 'MANUAL',
  purchase_allowance_rule: 'NONE',
  manual_tube_metrics: false,
  coating_unit_area_sqm: '0.0400',
  purchase_unit_weight_kg: '0.4435',
  long_material_unit_weight_kg: '2.7053',
  raw_values: { tube_formula_snapshot: {} },
  notes: ''
};
const selection = {
  catalog_id: 'c1',
  catalog_version: 'old',
  scope: 'BASE',
  processing_state: 'RAW',
  unit_id: 'u1',
  unit_name: '根',
  attributes: { material: '铁', shape: '矩形管', section_size: '25*15', thickness: '1.5' }
};
const versioned = (lines: object[] = [saved]) => ({
  data: {
    id: 'b1',
    status: 'PENDING_CONFIRMATION',
    order_quantity: '100',
    current_order_quantity: '100',
    product_information_confirmed: true,
    sections: [{ id: 's1', title: '管材类', section_type: 'PROFILE', lines }],
    configured_field_labels: {}
  },
  etag: 'v1'
});
const formula = (weight: string) =>
  ({
    formula_version: '1',
    coating_unit_area_sqm: '0.05',
    purchase_unit_weight_kg: '0.5',
    long_material_unit_weight_kg: weight
  }) as never;

interface Editor {
  sections: BomSectionInput[];
  editingLineDraft: BomLineInput;
  lineDrawerVisible: boolean;
  hasUnsavedLines: () => boolean;
  persistDraft: () => Promise<boolean>;
  submitVerification: () => Promise<void>;
  tubeCalculations: (line: BomLineInput) => Record<string, string>;
  applyLineDrawer: () => Promise<void>;
}
const elementPlus = createRequire(import.meta.url)('element-plus').default as typeof ElementPlus;
const dialog = {
  props: ['modelValue', 'title'],
  template: '<section v-if="modelValue" :aria-label="title"><slot /><slot name="footer" /></section>'
};
let wrapper: VueWrapper;

async function open(lines?: object[]) {
  vi.mocked(api.fetchBomForEdit).mockResolvedValue(structuredClone(versioned(lines)) as never);
  wrapper = mount(BomEditorView, {
    attachTo: document.body,
    global: {
      plugins: [elementPlus],
      stubs: { AppWindowDialog: dialog, BomPrintDocument: true, BomLineImageSummary: true, BomProductImage: true }
    }
  });
  await flushPromises();
  const vm = editorOf<Editor>(wrapper);
  return { vm, line: () => vm.sections.find(section => section.section_type === 'PROFILE')!.lines[0]! };
}
const input = (label: string, row = 0) => wrapper.findAll(`.material-table input[aria-label="${label}"]`)[row]!;
const cell = (label: string, row = 0) => {
  const index = wrapper.findAll('.material-table .el-table__header th').findIndex(item => item.text() === label);
  return wrapper.findAll('.material-table .el-table__row')[row]!.findAll('td')[index]!.text();
};
const click = (label: string) =>
  wrapper
    .findAll('button')
    .find(item => item.text() === label)!
    .trigger('click');

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.clearAllMocks();
  vi.mocked(api.previewBomTubeCalculation).mockResolvedValue(formula('3'));
  vi.mocked(api.previewBomMaterialSave).mockResolvedValue({ confirmation_token: null, new_materials: [] });
  vi.mocked(api.saveBomDraft).mockImplementation(
    async (_id, sections) =>
      ({ data: { ...versioned().data, sections: JSON.parse(JSON.stringify(sections)) }, etag: 'v2' }) as never
  );
  vi.mocked(catalogApi.fetchMaterialCatalogOptions).mockResolvedValue({ categories: [] } as never);
  vi.mocked(catalogApi.fetchMaterialCatalogs).mockResolvedValue({
    data: [],
    meta: { total: 0, total_pages: 0 }
  } as never);
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
  ElMessage.closeAll();
  vi.useRealTimers();
});

describe('管材在表格里直接编辑', () => {
  it('打开时只显示已保存的结果，不重算也不算作有修改', async () => {
    const { vm } = await open();
    await vi.advanceTimersByTimeAsync(1_000);
    expect(cell('材质')).toBe('铁');
    expect(cell('规格')).toBe('25*15*1.5');
    expect(cell('形状')).toBe('矩形管');
    expect(cell('采购根数')).toBe('34');
    expect(cell('单支重量（kg）')).toBe('0.4435');
    expect(cell('喷塑面积（㎡）')).toBe('0.04');
    const headers = wrapper.findAll('.material-table .el-table__header th').map(item => item.text());
    expect(headers.filter(label => /余量|备注/.test(label))).toEqual([]);
    expect(cell('建议采购重量（kg）')).toBe('91.9802');
    expect(api.previewBomTubeCalculation).not.toHaveBeenCalled();
    expect(vm.hasUnsavedLines()).toBe(false);
  });

  it('改长度后自动重算重量，不用打开弹窗', async () => {
    const { vm, line } = await open();
    await input('切割长度（mm）').setValue('600');
    expect(cell('单支重量（kg）')).toBe('…');
    await vi.advanceTimersByTimeAsync(300);
    await flushPromises();
    expect(api.previewBomTubeCalculation).toHaveBeenCalledTimes(1);
    expect(api.previewBomTubeCalculation).toHaveBeenCalledWith(expect.objectContaining({ length_value: '600' }));
    expect(line().purchase_unit_weight_kg).toBe('0.5');
    expect(cell('建议采购重量（kg）')).toBe('102');
    expect(vm.lineDrawerVisible).toBe(false);
  });

  it('刚改完就保存，会等重量算好再提交', async () => {
    const { vm } = await open();
    await input('切割支数').setValue('5');
    expect(await vm.persistDraft()).toBe(true);
    const [, sections] = vi.mocked(api.saveBomDraft).mock.calls[0]!;
    expect(sections[0]!.lines[0]).toMatchObject({
      tube_cut_piece_count: '5',
      purchase_unit_weight_kg: '0.5',
      long_material_unit_weight_kg: '3'
    });
  });

  it('填错时离开这一格就标出来；确认时没填的也一起标，且不提交', async () => {
    const { vm } = await open();
    await input('切割支数').setValue('2.5');
    expect(wrapper.find('.cell-error').exists()).toBe(false);
    await input('切割支数').trigger('blur');
    expect(wrapper.get('.cell-error').text()).toBe('填正整数');
    await input('切割支数').setValue('6');
    expect(wrapper.find('.cell-error').exists()).toBe(false);
    await click('添加材料');
    await flushPromises();
    expect(vm.lineDrawerVisible).toBe(false);
    expect(wrapper.findAll('.cell-error')).toHaveLength(0);
    await vm.submitVerification();
    await flushPromises();
    expect(wrapper.findAll('.cell-error').map(item => item.text())).toEqual([
      '请选择品名',
      '填正整数',
      '填正整数',
      '填正整数'
    ]);
    expect(api.saveBomDraft).not.toHaveBeenCalled();
  });

  it('原材料长度不够切时当场说明', async () => {
    await open();
    expect(input('原材料长度（m）').attributes('placeholder')).toBe('3.05');
    await input('原材料长度（m）').setValue('1');
    await input('原材料长度（m）').trigger('blur');
    await flushPromises();
    expect(wrapper.get('.cell-error').text()).toBe('不够切 6 支');
  });

  it('公式算不出重量时，在重量那一格提示去编辑窗口填', async () => {
    vi.mocked(api.previewBomTubeCalculation).mockRejectedValue(new Error('没有对应公式'));
    await open();
    await input('切割长度（mm）').setValue('600');
    await vi.advanceTimersByTimeAsync(300);
    await flushPromises();
    expect(cell('建议采购重量（kg）')).toBe('点“编辑”补填');
    await input('切割长度（mm）').setValue('');
    await vi.advanceTimersByTimeAsync(300);
    await flushPromises();
    expect(cell('建议采购重量（kg）')).toBe('—');
  });

  it('公式不支持的形状手填重量，弹窗应用后不会被表格清掉', async () => {
    const special = { ...saved, tube_shape: 'D形管', manual_tube_metrics: true, long_material_unit_weight_kg: '4' };
    const { vm, line } = await open([special]);
    await wrapper.get('.material-table [aria-label="编辑当前行"]').trigger('click');
    await flushPromises();
    expect(vm.lineDrawerVisible).toBe(true);
    Object.assign(vm.editingLineDraft, {
      length_value: '550',
      coating_unit_area_sqm: '0.07',
      purchase_unit_weight_kg: '0.66',
      long_material_unit_weight_kg: '4.5'
    });
    await vi.advanceTimersByTimeAsync(300);
    Object.assign(vm.editingLineDraft, {
      manual_tube_metrics: true,
      coating_unit_area_sqm: '0.07',
      purchase_unit_weight_kg: '0.66',
      long_material_unit_weight_kg: '4.5'
    });
    await vm.applyLineDrawer();
    await vi.advanceTimersByTimeAsync(500);
    expect(vm.lineDrawerVisible).toBe(false);
    expect(line()).toMatchObject({
      length_value: '550',
      coating_unit_area_sqm: '0.07',
      purchase_unit_weight_kg: '0.66',
      long_material_unit_weight_kg: '4.5'
    });
    expect(api.previewBomTubeCalculation).not.toHaveBeenCalled();
  });

  it('换了切割长度，没有人工选过的余量回到自动；人工选过的不动', async () => {
    const { vm, line } = await open([{ ...saved, material_catalog_id: 'c1', material_selection_snapshot: selection }]);
    await input('切割长度（mm）').setValue('600');
    await flushPromises();
    expect(line()).toMatchObject({ purchase_allowance_mode: 'AUTO' });
    expect(vm.tubeCalculations(line()).purchase_allowance_bar_count).toBe('5');
    line().purchase_allowance_user_selected = true;
    line().purchase_allowance_mode = 'MANUAL';
    line().purchase_allowance_rule = 'PLUS_8';
    await input('切割长度（mm）').setValue('700');
    await flushPromises();
    expect(line()).toMatchObject({ purchase_allowance_mode: 'MANUAL', purchase_allowance_rule: 'PLUS_8' });
    expect(vm.tubeCalculations(line()).purchase_allowance_bar_count).toBe('8');
  });

  describe('复制到下一行', () => {
    const catalogLine = {
      ...saved,
      notes: '两端倒角',
      material_catalog_id: 'c1',
      material_selection_snapshot: selection
    };
    const copyFirst = async () => {
      await wrapper.get('.material-table [aria-label="复制到下一行"]').trigger('click');
      await flushPromises();
    };

    it('紧跟在原行下面，材料和数量一样，按最新原料版本保存', async () => {
      vi.mocked(catalogApi.fetchMaterialCatalog).mockResolvedValue({ data: { id: 'c1', updated_at: 'new' } } as never);
      const { vm } = await open([
        { ...catalogLine, images: [{ id: 'img', position: 1, content_url: '/x' }] },
        { ...catalogLine, id: 'pipe-2', part_name: '靠背弯管' }
      ]);
      await copyFirst();
      const { lines } = vm.sections.find(section => section.section_type === 'PROFILE')!;
      expect(lines.map(line => line.part_name)).toEqual(['椅架前脚管', '椅架前脚管', '靠背弯管']);
      expect(lines[1]).toMatchObject({
        length_value: '500',
        unit_consumption: '2',
        tube_cut_piece_count: '6',
        notes: '两端倒角',
        images: [],
        material_selection: { catalog_version: 'new', attributes: selection.attributes },
        purchase_unit_weight_kg: '0.5'
      });
      expect(lines[1]!.id).toBeUndefined();
      expect(lines[0]!.images).toHaveLength(1);
      expect(vm.lineDrawerVisible).toBe(false);
      await input('切割长度（mm）', 1).setValue('800');
      expect(lines[0]!.length_value).toBe('500');
      expect(await vm.persistDraft()).toBe(true);
      expect(vi.mocked(api.saveBomDraft).mock.calls[0]![1][0]!.lines).toHaveLength(3);
    });

    it('品名已归档的不复制；原料读取失败时不增加半成的行', async () => {
      const { vm } = await open([{ ...catalogLine, material_catalog_archived: true }]);
      const lines = () => vm.sections.find(section => section.section_type === 'PROFILE')!.lines;
      await copyFirst();
      expect(lines()).toHaveLength(1);
      expect(catalogApi.fetchMaterialCatalog).not.toHaveBeenCalled();
      lines()[0]!.material_catalog_archived = false;
      vi.mocked(catalogApi.fetchMaterialCatalog).mockRejectedValue(new Error('offline'));
      await copyFirst();
      expect(lines()).toHaveLength(1);
    });
  });

  it('弹窗应用后仍能接着在表格里改，每次只重算一回', async () => {
    const { vm, line } = await open();
    await wrapper.get('.material-table [aria-label="编辑当前行"]').trigger('click');
    await vi.advanceTimersByTimeAsync(300);
    vm.editingLineDraft.unit_consumption = '3';
    await vm.applyLineDrawer();
    await vi.advanceTimersByTimeAsync(500);
    expect(line().unit_consumption).toBe('3');
    vi.mocked(api.previewBomTubeCalculation).mockClear();
    await input('切割长度（mm）').setValue('700');
    await vi.advanceTimersByTimeAsync(300);
    expect(api.previewBomTubeCalculation).toHaveBeenCalledTimes(1);
    expect(line().long_material_unit_weight_kg).toBe('3');
  });
});
