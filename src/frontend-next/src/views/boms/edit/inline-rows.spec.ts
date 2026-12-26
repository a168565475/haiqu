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
  previewBomHardwareWeight: vi.fn(),
  previewBomMaterialSave: vi.fn(),
  saveBomDraft: vi.fn(),
  uploadBomLineImages: vi.fn(),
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

const snapshot = (attributes: Record<string, string>, more: object = {}) => ({
  catalog_id: 'c1',
  catalog_version: 'old',
  scope: 'BASE',
  processing_state: 'RAW',
  unit_id: 'u1',
  unit_name: '个',
  attributes,
  ...more
});
const washer = {
  id: 'washer',
  part_name: '平垫片',
  material: '铁',
  specification: '12*6*1',
  unit: '个',
  unit_consumption: '8',
  material_catalog_id: 'c1',
  material_selection_snapshot: snapshot({ material: '铁', specification: '12*6*1' }),
  hardware_weight_mode: 'AUTO',
  hardware_weight_input: { kind: 'PLAIN_WASHER', material: '铁', specification: '12*6*1' },
  hardware_weight_snapshot: { method: 'WASHER' },
  unit_material_weight_kg: '0.001'
};
const bom = (title: string, lines: object[]) => ({
  data: {
    id: 'b1',
    status: 'PENDING_CONFIRMATION',
    order_quantity: '100',
    current_order_quantity: '100',
    product_information_confirmed: true,
    sections: [{ id: 's1', title, section_type: 'ACCESSORY', lines }],
    configured_field_labels: {}
  },
  etag: 'v1'
});

interface Editor {
  sections: BomSectionInput[];
  activeSectionIndex: number;
  lineDrawerVisible: boolean;
  hasUnsavedLines: () => boolean;
  persistDraft: () => Promise<boolean>;
  submitVerification: () => Promise<void>;
}
const elementPlus = createRequire(import.meta.url)('element-plus').default as typeof ElementPlus;
let wrapper: VueWrapper;

async function open(title: string, lines: object[]) {
  vi.mocked(api.fetchBomForEdit).mockResolvedValue(structuredClone(bom(title, lines)) as never);
  wrapper = mount(BomEditorView, {
    attachTo: document.body,
    global: {
      plugins: [elementPlus],
      stubs: { AppWindowDialog: true, BomPrintDocument: true, BomLineImageSummary: true, BomProductImage: true }
    }
  });
  await flushPromises();
  const vm = editorOf<Editor>(wrapper);
  vm.activeSectionIndex = vm.sections.findIndex(section => section.title === title);
  await flushPromises();
  return { vm, lines: (): BomLineInput[] => vm.sections.find(section => section.title === title)!.lines };
}
const rowAt = (row: number) => wrapper.findAll('.material-table .el-table__row')[row]!;
const input = (label: string, row = 0) => rowAt(row).get(`input[aria-label="${label}"]`);
const errors = () => wrapper.findAll('.cell-error').map(item => item.text());
async function copy(row = 0) {
  await rowAt(row).get('[aria-label="复制到下一行"]').trigger('click');
  await flushPromises();
}
const savedLines = () => vi.mocked(api.saveBomDraft).mock.calls[0]![1].flatMap(section => section.lines);

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.clearAllMocks();
  vi.mocked(api.previewBomHardwareWeight).mockResolvedValue({
    unit_material_weight_kg: '0.002',
    calculation_snapshot: {}
  } as never);
  vi.mocked(api.previewBomMaterialSave).mockResolvedValue({ confirmation_token: null, new_materials: [] });
  vi.mocked(api.saveBomDraft).mockImplementation(async () => ({ ...bom('五金件', []), etag: 'v2' }) as never);
  vi.mocked(catalogApi.fetchMaterialCatalog).mockImplementation(
    async id =>
      ({ data: { id, updated_at: 'new', category_key: 'HARDWARE', spray_enabled: false, values: [] } }) as never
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

describe('五金等分类在表格里直接编辑', () => {
  it('打开时不重算、不算有修改；换规格后自动重算重量', async () => {
    const { vm, lines } = await open('五金件', [washer]);
    await vi.advanceTimersByTimeAsync(500);
    expect(vm.hasUnsavedLines()).toBe(false);
    expect(api.previewBomHardwareWeight).not.toHaveBeenCalled();
    lines()[0]!.material_selection = snapshot({ material: '铁', specification: '16*8*1' }) as never;
    lines()[0]!.specification = '16*8*1';
    await vi.advanceTimersByTimeAsync(500);
    await flushPromises();
    expect(lines()[0]!.unit_material_weight_kg).toBe('0.002');
  });

  it('算不出重量时提示直接填，填了就按手填的算', async () => {
    vi.mocked(api.previewBomHardwareWeight).mockRejectedValue(new Error('规格无法识别'));
    const { lines } = await open('五金件', [washer]);
    lines()[0]!.material_selection = snapshot({ material: '铁', specification: '异形' }) as never;
    lines()[0]!.specification = '异形';
    await vi.advanceTimersByTimeAsync(500);
    await flushPromises();
    expect(errors()).toEqual(['算不出，请直接填']);
    await input('单个材料重量（kg）').setValue('0.003');
    await flushPromises();
    expect(errors()).toEqual([]);
    expect(lines()[0]).toMatchObject({ hardware_weight_mode: 'MANUAL', unit_material_weight_kg: '0.003' });
  });

  it('“添加材料”直接在表格里加一行，不先弹窗；填错离开就提示', async () => {
    const { vm, lines } = await open('五金件', [washer]);
    await wrapper
      .findAll('button')
      .find(item => item.text() === '添加材料')!
      .trigger('click');
    await flushPromises();
    expect(lines()).toHaveLength(2);
    expect(vm.lineDrawerVisible).toBe(false);
    await input('单个用量').setValue('十二');
    await input('单个用量').trigger('blur');
    expect(errors()).toEqual(['填数字']);
    await input('单个用量').setValue('12');
    await vm.submitVerification();
    await flushPromises();
    expect(errors()).toEqual(['请选择品名']);
    expect(await vm.persistDraft()).toBe(true);
  });

  it('表格不放备注和图片，没有回车新增的提示', async () => {
    await open('五金件', [washer]);
    const headers = wrapper.findAll('.material-table .el-table__header th').map(item => item.text());
    expect(headers.filter(label => /备注|图片|喷塑单个面积/.test(label))).toEqual([]);
    expect(wrapper.text()).not.toContain('按回车新增');
  });
});

describe('复制到下一行', () => {
  it('五金按最新原料版本复制，重量重新算过再保存', async () => {
    const { vm, lines } = await open('五金件', [washer, { ...washer, id: 'other', part_name: '铆钉' }]);
    await copy();
    expect(lines().map(line => line.part_name)).toEqual(['平垫片', '平垫片', '铆钉']);
    expect(lines()[1]).toMatchObject({
      unit_consumption: '8',
      unit_material_weight_kg: '0.002',
      material_selection: { catalog_version: 'new', unit_id: 'u1' }
    });
    expect(lines()[1]!.id).toBeUndefined();
    expect(lines()[0]!.unit_material_weight_kg).toBe('0.001');
    expect(await vm.persistDraft()).toBe(true);
    expect(savedLines()).toHaveLength(3);
  });

  it('包材去掉已停用的属性，用量和是否采购照旧', async () => {
    const carton = {
      ...washer,
      hardware_weight_mode: undefined,
      part_name: '外箱',
      units_per_box: '4',
      purchase_required: false,
      material_selection_snapshot: snapshot({ size: '82*22*20', box_type: '平口', printing: '单色' })
    };
    const { lines } = await open('包材类', [carton]);
    await copy();
    expect(lines()[1]).toMatchObject({ units_per_box: '4', purchase_required: false });
    expect(lines()[1]!.material_selection!.attributes).toEqual({ size: '82*22*20' });
  });

  it('部位连同裁片一起复制，新裁片挂在新部位下面', async () => {
    const component = { ...washer, hardware_weight_mode: undefined, material_selection_snapshot: undefined };
    const { lines } = await open('裁剪明细', [
      { ...component, id: 'part', component_kind: 'SEWN_PART', part_name: '座布', parts_per_product: 1 },
      {
        ...component,
        id: 'piece',
        component_kind: 'CUT_PIECE',
        part_name: '靠背布',
        parent_part_id: 'part',
        pieces_per_part: 2
      },
      { ...component, id: 'last', component_kind: 'SEWN_PART', part_name: '边布', parts_per_product: 1 }
    ]);
    await copy();
    expect(lines().map(line => line.part_name)).toEqual(['座布', '靠背布', '座布', '靠背布', '边布']);
    expect(lines()[3]).toMatchObject({ parent_part_id: null, parent_part_client_key: lines()[2]!.client_key });
    await copy(1);
    expect(lines()[2]).toMatchObject({ part_name: '靠背布', parent_part_id: 'part', pieces_per_part: 2 });
  });

  it('打开时裁片排到自己的部位下面，不算有修改；从部位加裁片直接归属', async () => {
    const component = { ...washer, hardware_weight_mode: undefined, material_selection_snapshot: undefined };
    const { vm, lines } = await open('裁剪明细', [
      {
        ...component,
        id: 'a',
        component_kind: 'SEWN_PART',
        part_name: '座布',
        parts_per_product: 1,
        fabric_source_line_id: 'f1'
      },
      { ...component, id: 'b', component_kind: 'SEWN_PART', part_name: '边布', parts_per_product: 1 },
      {
        ...component,
        id: 'a1',
        component_kind: 'CUT_PIECE',
        part_name: '面层',
        parent_part_id: 'a',
        pieces_per_part: 1
      },
      {
        ...component,
        id: 'b1',
        component_kind: 'CUT_PIECE',
        part_name: '里层',
        parent_part_id: 'b',
        pieces_per_part: 1
      }
    ]);
    expect(lines().map(line => line.part_name)).toEqual(['座布', '面层', '边布', '里层']);
    expect(vm.hasUnsavedLines()).toBe(false);
    const headers = wrapper.findAll('.material-table .el-table__header th').map(item => item.text());
    expect(headers).not.toContain('类型');
    expect(headers).not.toContain('所属部位');
    expect(rowAt(1).get('[title]').attributes('title')).toBe('属于部位“座布”');
    const addButton = () =>
      rowAt(0)
        .findAll('button')
        .find(item => item.text() === '加裁片')!;
    await addButton().trigger('click');
    await flushPromises();
    expect(lines()).toHaveLength(5);
    expect(lines()[2]).toMatchObject({
      component_kind: 'CUT_PIECE',
      parent_part_id: 'a',
      pieces_per_part: 1,
      unit: '片',
      fabric_source_line_id: 'f1'
    });
    await vi.advanceTimersByTimeAsync(100);
    await flushPromises();
    expect(rowAt(2).get('.material-name-trigger').classes()).toContain('is-open');
    await addButton().trigger('click');
    expect(lines()).toHaveLength(5);
  });

  it('旧口径的裁片不能直接复制', async () => {
    const { lines } = await open('裁剪明细', [{ ...washer, component_kind: '', part_name: '历史裁片' }]);
    await copy();
    expect(lines()).toHaveLength(1);
    expect(catalogApi.fetchMaterialCatalog).not.toHaveBeenCalled();
  });
});

describe('已停用的旧品名', () => {
  const retired = { ...washer, part_name: '放松螺帽', material_catalog_archived: true };
  const replaced = {
    data: [{ id: 'c2', name: '防松螺母', via_archived_name: true }],
    meta: { total: 1, total_pages: 1 }
  };

  it('在那一行写明改用什么，确认时切过去说明是哪一行', async () => {
    vi.mocked(catalogApi.fetchMaterialCatalogs).mockResolvedValue(replaced as never);
    const warn = vi.spyOn(ElMessage, 'warning');
    const { vm } = await open('五金件', [washer, retired]);
    expect(errors()).toEqual(['已停用，改用：防松螺母']);
    expect(rowAt(1).get('.cell-error').classes()).toContain('is-warning');
    expect(wrapper.text()).not.toContain('归档');
    vm.activeSectionIndex = 0;
    await wrapper
      .findAll('button')
      .find(item => item.text() === '确认 BOM')!
      .trigger('click');
    expect(warn).toHaveBeenCalledWith('“五金件”第 2 行的“放松螺帽”已停用，请改用“防松螺母”后再确认。');
    expect(vm.sections[vm.activeSectionIndex]!.title).toBe('五金件');
    expect(api.saveBomDraft).not.toHaveBeenCalled();
    warn.mockRestore();
  });

  it('查不到新品名时只提示重选', async () => {
    vi.mocked(catalogApi.fetchMaterialCatalogs).mockRejectedValue(new Error('offline'));
    await open('五金件', [retired]);
    expect(errors()).toEqual(['已停用，请重选品名']);
  });
});

it('编辑窗口打开时按 Ctrl+V 直接上传用料图片，没打开时不上传', async () => {
  const image = { id: 'img', position: 1, name: '截图.png', size_bytes: 1, content_url: '/x' };
  vi.mocked(api.uploadBomLineImages).mockResolvedValue({ images: [image], etag: 'v2' } as never);
  const { vm, lines } = await open('五金件', [washer]);
  const paste = async () => {
    const file = new File(['x'], 'image.png', { type: 'image/png' });
    const clipboardData = { getData: () => '', items: [{ kind: 'file', type: file.type, getAsFile: () => file }] };
    document.dispatchEvent(Object.assign(new Event('paste', { cancelable: true }), { clipboardData }));
    await flushPromises();
  };
  await paste();
  expect(api.uploadBomLineImages).not.toHaveBeenCalled();
  await rowAt(0).get('[aria-label="编辑当前行"]').trigger('click');
  await flushPromises();
  expect(vm.lineDrawerVisible).toBe(true);
  await paste();
  expect(api.uploadBomLineImages).toHaveBeenCalledOnce();
  expect(api.uploadBomLineImages).toHaveBeenCalledWith('b1', 'washer', [expect.any(File)], 'v1');
  expect(lines()[0]!.images).toEqual([image]);
});
