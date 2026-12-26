import { computed, defineComponent, h, ref } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { BomLineInput } from '@/types/bom';
import { blankLine } from '../bomEditorHelpers';
import MaterialTable from './modules/material-table.vue';
import { provideBomEditor } from './use-bom-editor';
import type { BomEditor } from './use-bom-editor';

const api = vi.hoisted(() => ({ detail: vi.fn() }));
vi.mock('@/api/materialCatalog', async original => ({
  ...(await original<typeof import('@/api/materialCatalog')>()),
  fetchMaterialCatalog: api.detail,
  materialCatalogError: (error: Error) => error.message
}));

let wrapper: VueWrapper | undefined;

/** 只给表格要用到的编辑器状态，其余行为在编辑页测试里覆盖 */
function editorStub(title: string, lines: BomLineInput[], overrides: Record<string, unknown> = {}) {
  const none = () => [];
  const state = {
    bom: ref({ order_quantity: '25' }),
    activeSection: ref({ title, section_type: 'ACCESSORY', lines }),
    selectedLineIndex: ref(-1),
    canEdit: ref(true),
    canReviewCatalog: ref(true),
    canAddCatalogName: ref(true),
    canEditCatalogAttributes: ref(true),
    editorReferenceOptions: ref<{ component_units: unknown[] }>({ component_units: [] }),
    editorReferenceOptionsLoading: ref(false),
    pendingCatalogIds: ref(new Set<string>()),
    aiCreatedByLine: ref(new Map<string, string[]>()),
    catalogRefreshKey: ref(0),
    tubeCoatingColors: ref([]),
    tubeOptionsLoading: ref(false),
    componentSourceLines: ref<BomLineInput[]>([]),
    componentSourceOptions: ref<BomLineInput[]>([]),
    openLineDrawer: vi.fn(),
    copyToNextLine: vi.fn(),
    settleTube: vi.fn().mockResolvedValue(true),
    lineErrors: () => ({}),
    retiredNote: (line: BomLineInput) => (line.material_catalog_archived ? '已停用，改用：防松螺母' : ''),
    choosingNameIndex: ref(-1),
    revealedLineIndex: ref(-1),
    isMissing: () => false,
    flagText: () => '',
    rememberTemplate: vi.fn(),
    addPiece: vi.fn(),
    touchLine: vi.fn(),
    tubeLoading: () => false,
    hardwareLoading: () => false,
    hardwareWeightProblem: () => '',
    hardwareWeightReminder: () => '',
    removeLine: vi.fn(),
    openLineImageManager: vi.fn(),
    requestComponentType: vi.fn(),
    updateCatalogDraftVersions: vi.fn(),
    tubeCalculations: () => ({}),
    cuttingQuantities: () => ({}),
    legacyPipeCuttingValues: () => null,
    formatHardwareColor: String,
    auxiliaryLineHasActiveProduct: () => false,
    auxiliarySpecificationOptions: none,
    auxiliaryColorOptions: none,
    auxiliaryMaterialOptions: none,
    fabricSpecificationOptions: none,
    fabricMaterialOptions: none,
    fabricColorOptions: none,
    fabricWidthOptions: none,
    fabricColorSnapshot: () => '',
    ...overrides
  };
  return state;
}

async function open(title: string, lines: BomLineInput[], overrides?: Record<string, unknown>) {
  const editor = editorStub(title, lines, overrides);
  const host = defineComponent({
    setup() {
      provideBomEditor(editor as unknown as BomEditor);
      return () => h(MaterialTable);
    }
  });
  wrapper = mount(host, { attachTo: document.body, global: { plugins: [ElementPlus] } });
  await flushPromises();
  return { page: wrapper, editor, lines: editor.activeSection.value.lines };
}

const headers = (page: VueWrapper) => page.findAll('.el-table__header-wrapper th').map(cell => cell.text());
const rows = (page: VueWrapper) => page.findAll('.el-table__body-wrapper tbody tr');
const cell = (page: VueWrapper, row: number, label: string) =>
  rows(page)[row].findAll('td')[headers(page).indexOf(label)];
const selects = (page: VueWrapper, label: string) =>
  page.findAllComponents({ name: 'ElSelect' }).filter(item => item.props('ariaLabel') === label);

function hardwareLines() {
  return [
    { ...blankLine('个'), material_catalog_id: 'off', powder_coating_color: '历史颜色' },
    { ...blankLine('个'), material_catalog_id: 'on', powder_coating_color: '' },
    { ...blankLine('个'), material_catalog_id: 'off', powder_coating_color: '' }
  ];
}

function cuttingLines() {
  const part = { ...blankLine('个'), component_kind: 'SEWN_PART' as const, part_name: '椅面', parts_per_product: 1 };
  const piece = {
    ...blankLine('片'),
    component_kind: 'CUT_PIECE' as const,
    part_name: '座面',
    parent_part_client_key: part.client_key,
    pieces_per_part: 2
  };
  return { part, piece };
}

beforeEach(() => {
  api.detail.mockReset();
  api.detail.mockImplementation(async (id: string) => ({
    data: { id, category_key: 'HARDWARE', spray_enabled: id === 'on' }
  }));
});
afterEach(() => {
  wrapper?.unmount();
  wrapper = undefined;
});

describe('各分区共用的列', () => {
  it('管材规格只补缺少的壁厚，不改原数据', async () => {
    const lines = [
      { ...blankLine('根'), tube_shape: '圆管', specification: '16', tube_diameter: '16', tube_thickness: '0.7' },
      { ...blankLine('根'), tube_shape: '矩形管', tube_diameter: '35*25', tube_thickness: '1.0' },
      { ...blankLine('根'), specification: '25', tube_diameter: '25' },
      { ...blankLine('根'), specification: '旧规格' }
    ];
    const original = structuredClone(lines);
    const { page } = await open('管材类', lines);
    expect(lines.map((_, index) => cell(page, index, '规格').text())).toEqual(['16*0.7', '35*25*1.0', '25', '旧规格']);
    expect(lines).toEqual(original);
  });

  it.each(['管材类', '五金件', '塑料件类', '辅料类', '面料类', '包材类'])(
    '%s 只标待核的行，选定后移除，撤销后恢复',
    async title => {
      const lines = ['pending', 'normal'].map(id => ({ ...blankLine('个'), id, part_name: '相同品名' }));
      const { page, editor } = await open(title, lines, {
        pendingCatalogIds: ref(new Set(['pending'])),
        aiCreatedByLine: ref(new Map([['pending', ['品名 · 新品名', '属性 · 25mm']]]))
      });
      const marks = () => rows(page).map(row => row.find('.pending-catalog-tag').exists());
      expect(marks()).toEqual([true, false]);
      expect(page.findAll('.ai-created-tag')).toHaveLength(1);
      expect(page.get('.ai-created-tag').attributes('aria-label')).toContain('品名 · 新品名，属性 · 25mm');
      editor.pendingCatalogIds.value = new Set();
      editor.aiCreatedByLine.value = new Map();
      await flushPromises();
      expect(marks()).toEqual([false, false]);
      expect(page.find('.ai-created-tag').exists()).toBe(false);
      editor.pendingCatalogIds.value = new Set(['pending']);
      await flushPromises();
      expect(marks()).toEqual([true, false]);
    }
  );

  it('材料表就地选择外供，只作用于所选行；裁剪明细没有这一列', async () => {
    const { page, lines } = await open('五金件', hardwareLines());
    const purchase = selects(page, '是否采购');
    expect(purchase).toHaveLength(3);
    expect(purchase[0].props('modelValue')).toBe(true);
    purchase[0].vm.$emit('update:modelValue', false);
    await flushPromises();
    expect(lines.map(line => line.purchase_required ?? true)).toEqual([false, true, true]);
    page.unmount();
    const { page: cutting } = await open('裁剪明细', [cuttingLines().part]);
    expect(headers(cutting)).not.toContain('是否采购');
  });

  it('编辑和删除按行号触发，只读时没有操作列', async () => {
    const { page, editor } = await open('塑料件类', [blankLine('个'), blankLine('个')]);
    await page.findAll('[aria-label="编辑当前行"]')[1].trigger('click');
    await flushPromises();
    await page.findAll('[aria-label="删除当前行"]')[0].trigger('click');
    expect(editor.openLineDrawer).toHaveBeenCalledWith(1);
    expect(editor.removeLine).toHaveBeenCalledWith(0);
    editor.canEdit.value = false;
    await flushPromises();
    expect(page.find('[aria-label="编辑当前行"]').exists()).toBe(false);
    expect(page.get('input[aria-label="单个用量"]').attributes('disabled')).toBeDefined();
  });

  it('点击行选中该行', async () => {
    const { page, editor } = await open('塑料件类', [blankLine('个'), blankLine('个')]);
    await cell(page, 1, '序号').trigger('click');
    expect(editor.selectedLineIndex.value).toBe(1);
    expect(rows(page)[1].classes()).toContain('current-row');
  });
});

describe('五金按品名喷塑开关显示颜色下拉', () => {
  it('未开启的行只显示原值或横线，已开启的行可选；同品名只读取一次', async () => {
    const { page, lines } = await open('五金件', hardwareLines());
    expect(cell(page, 0, '喷塑颜色').find('.el-select').exists()).toBe(false);
    expect(cell(page, 0, '喷塑颜色').text()).toBe('历史颜色');
    expect(cell(page, 1, '喷塑颜色').find('.el-select').exists()).toBe(true);
    expect(cell(page, 2, '喷塑颜色').text()).toBe('—');
    expect(lines[0].powder_coating_color).toBe('历史颜色');
    expect(api.detail).toHaveBeenCalledTimes(2);
  });

  it('维护保存后按最新开关更新，读取失败给出重试且不当成未开启', async () => {
    const { page, editor } = await open('五金件', hardwareLines());
    api.detail.mockImplementation(async (id: string) => ({
      data: { id, category_key: 'HARDWARE', spray_enabled: true }
    }));
    editor.catalogRefreshKey.value = 1;
    await flushPromises();
    expect(selects(page, '喷塑颜色')).toHaveLength(3);
    api.detail.mockRejectedValueOnce(new Error('配置暂时不可用'));
    editor.catalogRefreshKey.value = 2;
    await flushPromises();
    expect(page.get('[role="alert"]').text()).toContain('配置读取失败');
    await page.get('[role="alert"] button').trigger('click');
    await flushPromises();
    expect(page.find('[role="alert"]').exists()).toBe(false);
    expect(selects(page, '喷塑颜色')).toHaveLength(3);
  });

  it('已停用的旧品名在品名下面写明改用什么，不读取喷塑配置', async () => {
    const line = { ...blankLine('个'), material_catalog_id: 'archived', material_catalog_archived: true };
    const { page } = await open('五金件', [line]);
    expect(api.detail).not.toHaveBeenCalled();
    expect(cell(page, 0, '品名').get('.cell-error.is-warning').text()).toBe('已停用，改用：防松螺母');
    expect(cell(page, 0, '喷塑颜色').text()).toBe('—');
    expect(page.text()).not.toContain('配置读取失败');
  });

  it('表格手动修改单重立即退出自动计算', async () => {
    const line: BomLineInput = {
      ...blankLine('个'),
      hardware_weight_mode: 'AUTO',
      hardware_weight_input: { kind: 'PLAIN_WASHER', material: '钢', specification: 'M6' } as never
    };
    const { page, lines } = await open('五金件', [line]);
    await cell(page, 0, '单个材料重量（kg）').get('input').setValue('0.0095');
    expect(lines[0]).toMatchObject({ hardware_weight_mode: 'MANUAL', unit_material_weight_kg: '0.0095' });
  });
});

describe('包材、面料的专有列', () => {
  it('包材不显示品号，按多少成品用一份算需求数量', async () => {
    const line = { ...blankLine('个'), part_name: '纸箱', packaging_material_number: 'PK-001', units_per_box: '10' };
    const { page, lines } = await open('包材类', [line]);
    expect(headers(page)).not.toContain('品号');
    expect(page.text()).not.toContain('PK-001');
    expect(cell(page, 0, '需求数量').text()).toBe('3');
    expect(lines[0].packaging_material_number).toBe('PK-001');
  });

  it('面料显示单耗，五金显示单个用量', async () => {
    const { page } = await open('面料类', []);
    expect(headers(page)).toContain('单耗');
    expect(headers(page)).not.toContain('单个用量');
    page.unmount();
    const { page: hardware } = await open('五金件', []);
    expect(headers(hardware)).toContain('单个用量');
    expect(headers(hardware)).not.toContain('单耗');
  });

  it('已选档面料的规格材质只显示文字，旧面料仍可选', async () => {
    const saved = { ...blankLine('米'), material_catalog_id: 'fabric', part_name: '牛津布', specification: '600D' };
    const { page } = await open('面料类', [saved, { ...blankLine('米'), id: 'old', part_name: '旧面料' }]);
    expect(selects(page, '规格')).toHaveLength(1);
    expect(cell(page, 0, '规格').text()).toBe('600D');
    expect(page.findAll('input[aria-label="裁片"]')).toHaveLength(1);
  });
});

describe('裁剪明细', () => {
  it('单件用量按类型保存到各自字段，旧行显示横线，订单需求跟着变', async () => {
    const { part, piece } = cuttingLines();
    const { page, editor, lines } = await open('裁剪明细', [
      part,
      piece,
      { ...blankLine('套'), part_name: '历史裁片' }
    ]);
    expect(cell(page, 2, '单件用量').text()).toBe('—');
    await page.get('input[aria-label="每产品部位数量"]').setValue('3');
    await page.get('input[aria-label="每部位用量"]').setValue('4');
    expect(lines[0].parts_per_product).toBe('3');
    expect(lines[1].pieces_per_part).toBe('4');
    expect(cell(page, 0, '订单需求').text()).toBe('75');
    expect(cell(page, 1, '订单需求').text()).toBe('300');
    editor.canEdit.value = false;
    await flushPromises();
    expect(page.get('input[aria-label="每产品部位数量"]').attributes('disabled')).toBeDefined();
    expect(page.get('.material-name-trigger').attributes('disabled')).toBeDefined();
  });

  it('没有旧裁片时不显示旧口径的三列', async () => {
    const { part, piece } = cuttingLines();
    const { page } = await open('裁剪明细', [part, piece]);
    expect(headers(page)).not.toContain('裁片量（片/套）');
    expect(headers(page)).toContain('订单需求');
  });

  it('单位使用真实候选并同步所选档案单位，没有候选时不造选项', async () => {
    const { part, piece } = cuttingLines();
    const selection = {
      catalog_version: 'v1',
      scope: 'BASE' as const,
      processing_state: 'PROCESSED' as const,
      attributes: {},
      unit_name: '片'
    };
    const { page, editor, lines } = await open(
      '裁剪明细',
      [
        { ...part, material_catalog_id: 'part', material_selection: { ...selection, unit_name: '个' } },
        { ...piece, material_catalog_id: 'piece', material_selection: selection }
      ],
      {
        editorReferenceOptions: ref({
          component_units: ['片', '个', '套'].map(name => ({ id: name, unit_name: name }))
        })
      }
    );
    const units = [...selects(page, '部位单位'), ...selects(page, '裁片单位')];
    expect(units).toHaveLength(2);
    for (const unit of units) {
      expect(unit.findAllComponents({ name: 'ElOption' }).map(item => item.props('value'))).toEqual(['片', '个', '套']);
      unit.vm.$emit('change', '套');
    }
    await flushPromises();
    expect(lines).toMatchObject([
      { unit: '套', material_selection: { unit_name: '套' } },
      { unit: '套', material_selection: { unit_name: '套' } }
    ]);
    editor.editorReferenceOptions.value = { component_units: [] };
    await flushPromises();
    expect(units[0].findAllComponents({ name: 'ElOption' })).toHaveLength(0);
    expect(units[0].props('modelValue')).toBe('套');
  });

  it('归属面布可选可清空，不改规格、单位和子裁片来源', async () => {
    const { part, piece } = cuttingLines();
    const sources = [
      { ...blankLine('米'), id: 'source-a', part_name: '面布', fabric_color_name: '蓝色', fabric_color_code: 'B01' },
      { ...blankLine('米'), part_name: '底布', fabric_color_name: '米白', fabric_color_code: 'W01' }
    ];
    const { page, lines } = await open(
      '裁剪明细',
      [
        { ...part, specification: '部位规格', material: '错误自身材质' },
        { ...piece, fabric_source_line_id: 'source-a' }
      ],
      { componentSourceLines: ref(sources), componentSourceOptions: ref(sources) }
    );
    const face = selects(page, '归属面布')[0];
    const title = () => page.findAll('.component-source')[0].attributes('title');
    face.vm.$emit('change', 'source-a');
    await flushPromises();
    expect(lines[0].fabric_source_line_id).toBe('source-a');
    expect(title()).toContain('颜色：蓝色；色号：B01');
    face.vm.$emit('change', sources[1].client_key);
    await flushPromises();
    expect(lines[0]).toMatchObject({
      fabric_source_line_id: null,
      fabric_source_client_key: sources[1].client_key,
      specification: '部位规格',
      unit: '个'
    });
    expect(title()).toContain('颜色：米白；色号：W01');
    expect(page.text()).not.toContain('错误自身材质');
    face.vm.$emit('change', '');
    await flushPromises();
    expect(lines[0]).toMatchObject({ fabric_source_line_id: null, fabric_source_client_key: null });
    expect(lines[1].fabric_source_line_id).toBe('source-a');
  });

  it('来源只列本单面料，以前关联的辅料仍显示名称和规格', async () => {
    const fabric = { ...blankLine('米'), id: 'fabric', part_name: '布料', specification: '600D' };
    const tape = { ...blankLine('米'), id: 'old-tape', part_name: '织带', specification: '25mm' };
    const { part, piece } = cuttingLines();
    const { page } = await open('裁剪明细', [part, { ...piece, fabric_source_line_id: tape.id }], {
      componentSourceLines: ref([fabric, tape]),
      componentSourceOptions: computed(() => [fabric])
    });
    const source = selects(page, '来源原料')[0];
    expect(source.findAllComponents({ name: 'ElOption' }).map(item => item.props('value'))).toEqual(['fabric']);
    expect(source.text()).toContain('织带 · 25mm');
  });
});
