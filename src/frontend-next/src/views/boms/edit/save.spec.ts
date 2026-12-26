import { type VueWrapper, flushPromises, shallowMount } from '@vue/test-utils';
import ElementPlus, { ElMessage } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchBomPurchaseFlags } from '@/api/bomPurchasing';
import * as api from '@/api/boms';
import { hasAnyUnsavedChanges } from '@/hooks/use-unsaved-changes';
import type { BomLineInput, BomSectionInput } from '@/types/bom';
import { editorOf, editorParts } from '@/test/bom-editor';
import BomPendingCatalogDialog from '../BomPendingCatalogDialog.vue';
import { blankLine } from '../bomEditorHelpers';
import type { LineProblem } from './use-line-problems';
import BomEditorView from './index.vue';

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { bomId: 'b1' } }),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() })
}));
const permissions = vi.hoisted(() => ({ editable: true }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    hasPermission: (permission: string) => permission !== 'boms.change_bom' || permissions.editable,
    moduleCan: () => true
  })
}));
vi.mock('@/api/bomPurchasing', () => ({ fetchBomPurchaseFlags: vi.fn(() => Promise.resolve({})) }));
vi.mock('@/api/boms', async original => ({
  ...(await original<typeof import('@/api/boms')>()),
  fetchBomForEdit: vi.fn(),
  previewBomMaterialSave: vi.fn(),
  saveBomDraft: vi.fn(),
  verifyBom: vi.fn(),
  fetchBomPurchaseProblems: vi.fn().mockResolvedValue({}),
  fetchBomEditorReferenceOptions: vi.fn(),
  fetchBomHardwareMaterials: vi.fn(),
  fetchBomHardwareMaterialGroups: vi.fn(),
  fetchBomPlasticMaterials: vi.fn(),
  fetchBomPackagingMaterials: vi.fn(),
  fetchBomSemiFinishedMaterials: vi.fn()
}));
vi.mock('@/api/productionData', async original => ({
  ...(await original<typeof import('@/api/productionData')>()),
  fetchAllProductionDataRecords: vi.fn().mockResolvedValue([])
}));

const versioned = {
  data: {
    id: 'b1',
    status: 'PENDING_CONFIRMATION',
    order_quantity: '1000',
    current_order_quantity: '1000',
    product_information_confirmed: true,
    sections: [],
    configured_field_labels: {}
  },
  etag: 'v1'
};
const additions = {
  confirmation_token: 'token-1',
  new_materials: [
    {
      key: 'new-1',
      item_type: 'MATERIAL',
      category_name: '辅料',
      material_name: '织带',
      specification: '25mm',
      width: '',
      color_name: '黑色',
      color_label: '',
      material: '涤纶',
      unit_name: '米',
      warehouse_name: '原料仓',
      locations: [
        { section_title: '辅料类', line_number: 1 },
        { section_title: '辅料类', line_number: 2 }
      ]
    }
  ]
};
interface Editor {
  aiCreatedByLine: ReadonlyMap<string, string[]>;
  sections: BomSectionInput[];
  quantityReason: string;
  activeSectionIndex: number;
  addCatalogLine: () => void;
  followingLineDraft: (section: BomSectionInput, line: BomLineInput) => BomLineInput;
  blankLine: (unit?: string) => BomLineInput;
  persistDraft: () => Promise<boolean>;
  submitVerification: () => Promise<void>;
  changeRequest: { changes: unknown[] } | null;
  changeReason: string;
  answerChangeReason: (confirmed: boolean) => void;
  flagText: (line: { id: string }) => string;
  showPurchaseNotice: () => void;
  problemsTitle: string;
  problems: LineProblem[];
  problemsOpen: boolean;
  selectedLineIndex: number;
  missingCounts: number[];
}
const savedSections = () => vi.mocked(api.saveBomDraft).mock.calls[0]![1];
let wrapper: VueWrapper | undefined;
async function open(prepareAuxiliary = true) {
  wrapper = shallowMount(BomEditorView, {
    global: {
      plugins: [ElementPlus],
      renderStubDefaultSlot: true,
      stubs: { ...editorParts, ElTableColumn: { template: '<div />' } }
    }
  });
  await flushPromises();
  const vm = editorOf<Editor>(wrapper);
  const auxiliary = vm.sections.find(section => section.title === '辅料类')!;
  if (prepareAuxiliary) {
    vm.sections.forEach(section => {
      section.lines = [];
    });
    auxiliary.lines.push({
      ...vm.blankLine('米'),
      part_name: '织带',
      material: '涤纶',
      specification: '25mm',
      unit_consumption: '1',
      source_accessory_product_name_id: 'name',
      source_accessory_specification_id: 'spec',
      source_accessory_color_id: 'color',
      source_accessory_material_id: 'material'
    });
  }
  return { wrapper, vm, auxiliary };
}
beforeEach(() => {
  vi.clearAllMocks();
  permissions.editable = true;
  vi.mocked(api.fetchBomForEdit).mockResolvedValue(structuredClone(versioned) as never);
  vi.mocked(api.fetchBomEditorReferenceOptions).mockResolvedValue({
    auxiliary_products: [],
    accessory_materials: [],
    fabric_materials: [],
    fabric_specifications: [],
    fabric_widths: [],
    product_colors: []
  });
  vi.mocked(api.previewBomMaterialSave).mockResolvedValue({ confirmation_token: null, new_materials: [] });
  for (const fetcher of [
    api.fetchBomHardwareMaterials,
    api.fetchBomPlasticMaterials,
    api.fetchBomPackagingMaterials,
    api.fetchBomSemiFinishedMaterials
  ])
    vi.mocked(fetcher).mockResolvedValue({ data: [], meta: { page: 1, page_size: 20, total: 0, total_pages: 0 } });
  vi.mocked(api.saveBomDraft).mockImplementation(
    async (_id, sections) =>
      ({ data: { ...versioned.data, sections: JSON.parse(JSON.stringify(sections)) }, etag: 'v2' }) as never
  );
});
afterEach(() => {
  wrapper?.unmount();
  wrapper = undefined;
});

function importRecord() {
  const raw_values = { import_plan: { pending_new: true }, import_material_matching_deferred: true };
  const material = {
    ...blankLine('米'),
    id: 'line-a',
    raw_values,
    part_name: '织带',
    fabric_color_name: '黑色',
    specification: '2.5CM/丙纶',
    unit_consumption: '0.25',
    total_consumption: '250',
    purchase_required: false
  };
  return {
    ...versioned.data,
    sections: [
      {
        id: 'aux',
        title: '辅料类',
        section_type: 'FABRIC',
        lines: [material, { ...material, id: 'line-b' }, { ...material, id: 'line-c', material_catalog_id: 'old' }]
      },
      {
        id: 'cut',
        title: '裁剪明细',
        section_type: 'FABRIC',
        lines: [
          {
            ...blankLine('个'),
            id: 'part',
            part_name: '床面',
            component_kind: 'SEWN_PART',
            parts_per_product: 1,
            raw_values
          },
          {
            ...blankLine('片'),
            id: 'cut-a',
            part_name: '垫片',
            component_kind: 'CUT_PIECE',
            parent_part_id: 'part',
            pieces_per_part: 2,
            fabric_source_line_id: 'line-a',
            specification: '50*40cm',
            raw_values
          }
        ]
      }
    ]
  };
}

describe('BOM 填到一半的提醒', () => {
  it('刚打开不算改过，改了明细才算，保存后又不算', async () => {
    await open(false);
    expect(hasAnyUnsavedChanges()).toBe(false);
    wrapper!.unmount();
    const { vm } = await open();
    expect(hasAnyUnsavedChanges()).toBe(true);
    expect(await vm.persistDraft()).toBe(true);
    expect(hasAnyUnsavedChanges()).toBe(false);
  });
});

describe('导入草稿集中选档', () => {
  it('历史复制保留归档品名和规格供核对，阻止确认，人工选定可撤销，保存后不再待核', async () => {
    const data = importRecord();
    const source = data.sections[0].lines[2];
    Object.assign(source, { material_catalog_archived: true, raw_values: {} });
    const sections = [{ ...data.sections[0], lines: [source] }];
    vi.mocked(api.fetchBomForEdit).mockResolvedValue({
      ...versioned,
      data: { ...data, creation_method: 'COPY', sections }
    } as never);
    const { wrapper: page, vm, auxiliary } = await open(false);
    const original = {
      part_name: '织带',
      specification: '2.5CM/丙纶',
      unit: '米',
      material_catalog_id: 'old',
      material_catalog_archived: true
    };
    expect(auxiliary.lines[0]).toMatchObject(original);
    expect(page.text()).toContain('待核选档（1）');
    await vm.submitVerification();
    await flushPromises();
    expect(api.verifyBom).not.toHaveBeenCalled();
    expect(api.previewBomMaterialSave).not.toHaveBeenCalled();
    const dialog = page.getComponent(BomPendingCatalogDialog);
    const choose = () =>
      dialog.vm.$emit(
        'choose',
        'line-c',
        {
          id: 'new',
          category_key: 'AUXILIARY',
          name: '平纹织带',
          units: [{ unit_id: 'm', unit_name: '米' }]
        },
        {
          attributes: { specification: '25mm' },
          unit_id: 'm',
          catalog_version: 'v1',
          scope: 'BASE',
          processing_state: 'RAW'
        }
      );
    choose();
    expect(auxiliary.lines[0]).toMatchObject({
      material_catalog_id: 'new',
      material_catalog_archived: false,
      unit_consumption: '0.25'
    });
    dialog.vm.$emit('undo', 'line-c');
    expect(auxiliary.lines[0]).toMatchObject(original);
    choose();
    expect(await vm.persistDraft()).toBe(true);
    expect(page.text()).not.toContain('待核选档');
    expect(vm.sections.find(section => section.title === '辅料类')!.lines[0].material_catalog_id).toBe('new');
  });

  it('归档裁片重新选档不覆盖裁片尺寸、部位、来源和片数', async () => {
    const data = importRecord();
    Object.assign(data.sections[1].lines[1], { material_catalog_id: 'old', material_catalog_archived: true });
    vi.mocked(api.fetchBomForEdit).mockResolvedValue({ ...versioned, data } as never);
    const { wrapper: page, vm } = await open(false);
    await page
      .findAll('header button-stub, header el-button-stub')
      .find(button => button.text() === '待核选档（3）')!
      .trigger('click');
    const dialog = page.getComponent(BomPendingCatalogDialog);
    dialog.vm.$emit(
      'choose',
      'cut-a',
      { id: 'new', category_key: 'FABRIC_SEMI', name: '新裁片', updated_at: 'v2' },
      { attributes: { specification: '别的规格' }, unit_name: '片', processing_state: 'PROCESSED' }
    );
    const piece = vm.sections.find(section => section.title === '裁剪明细')!.lines[1];
    expect(piece).toMatchObject({
      part_name: '新裁片',
      unit: '片',
      specification: '50*40cm',
      parent_part_id: 'part',
      fabric_source_line_id: 'line-a',
      pieces_per_part: 2,
      material_catalog_id: 'new',
      material_catalog_archived: false,
      material_selection: { processing_state: 'PROCESSED', unit_name: '片' }
    });
    dialog.vm.$emit('undo', 'cut-a');
    expect(piece).toMatchObject({ part_name: '垫片', material_catalog_id: 'old', material_catalog_archived: true });
  });

  it('保留带色辅料分区，排除裁片、部位和已有档案，支持撤销、选定、部分保存及回读', async () => {
    const data = importRecord();
    Object.assign(data.sections[0].lines[0], { ai_created: ['本格新建待选 · 平纹织带'] });
    Object.assign(data.sections[0].lines[2], { ai_created: ['属性 · 25mm'] });
    vi.mocked(api.fetchBomForEdit).mockResolvedValue({ ...versioned, data } as never);
    const { wrapper: page, vm, auxiliary } = await open(false);
    expect(auxiliary.lines).toHaveLength(3);
    expect(vm.aiCreatedByLine.get('line-a')).toEqual(['本格新建待选 · 平纹织带']);
    expect(vm.aiCreatedByLine.get('line-c')).toEqual(['属性 · 25mm']);
    auxiliary.lines[2].specification = '新规格';
    expect(vm.aiCreatedByLine.has('line-c')).toBe(false);
    auxiliary.lines[2].specification = '2.5CM/丙纶';
    expect(vm.aiCreatedByLine.has('line-c')).toBe(true);
    const entry = page
      .findAll('header button-stub, header el-button-stub')
      .find(button => button.text() === '待核选档（2）')!;
    await entry.trigger('click');
    const dialog = page.getComponent(BomPendingCatalogDialog);
    const choose = () =>
      dialog.vm.$emit(
        'choose',
        'line-a',
        {
          id: 'catalog',
          category_key: 'AUXILIARY',
          name: '平纹织带',
          units: [{ unit_id: 'm', unit_name: '米' }]
        },
        {
          attributes: { specification: '25mm' },
          unit_id: 'm',
          catalog_version: 'v1',
          scope: 'BASE',
          processing_state: 'RAW'
        }
      );
    choose();
    await flushPromises();
    expect(entry.text()).toBe('待核选档（1）');
    expect(vm.aiCreatedByLine.has('line-a')).toBe(false);
    auxiliary.lines[0].notes = '保留这次编辑';
    dialog.vm.$emit('undo', 'line-a');
    await flushPromises();
    expect(entry.text()).toBe('待核选档（2）');
    expect(vm.aiCreatedByLine.get('line-a')).toEqual(['本格新建待选 · 平纹织带']);
    expect(auxiliary.lines[0]).toMatchObject({ part_name: '织带', specification: '2.5CM/丙纶', notes: '保留这次编辑' });
    choose();
    expect(await vm.persistDraft()).toBe(true);
    const [, sections, version] = vi.mocked(api.saveBomDraft).mock.calls[0];
    expect(version).toBe('v1');
    expect(JSON.stringify(sections)).not.toContain('ai_created');
    expect(sections.find(item => item.title === '辅料类')!.lines[0]).toMatchObject({
      id: 'line-a',
      material_catalog_id: 'catalog',
      part_name: '平纹织带',
      unit_consumption: '0.25',
      total_consumption: '250',
      purchase_required: false,
      material_selection: { unit_id: 'm' }
    });
    expect(sections.find(item => item.title === '辅料类')!.lines[1].pending_raw_material).toBeUndefined();
    expect(sections.find(item => item.title === '裁剪明细')!.lines[1]).toMatchObject({
      parent_part_id: 'part',
      fabric_source_line_id: 'line-a'
    });
    expect(page.findComponent(BomPendingCatalogDialog).exists()).toBe(false);
  });

  it('未选行误入新增预览时拒绝保存', async () => {
    vi.mocked(api.fetchBomForEdit).mockResolvedValue({ ...versioned, data: importRecord() } as never);
    vi.mocked(api.previewBomMaterialSave).mockResolvedValue(additions);
    const { vm } = await open(false);
    expect(await vm.persistDraft()).toBe(false);
    expect(api.previewBomMaterialSave).toHaveBeenCalledOnce();
    expect(api.saveBomDraft).not.toHaveBeenCalled();
  });

  it.each([
    ['VERIFIED', true],
    ['PENDING_CONFIRMATION', false]
  ] as const)('已确认或无编辑权限时隐藏入口 %s', async (status, canEdit) => {
    permissions.editable = canEdit;
    vi.mocked(api.fetchBomForEdit).mockResolvedValue({ ...versioned, data: { ...importRecord(), status } } as never);
    expect((await open(false)).wrapper.text()).not.toContain('待核选档');
  });

  it.each([
    ['胶带', true, true],
    ['纸箱', true, false],
    ['胶带', false, false]
  ] as const)('仅新版按单耗导入的普通包材允许无每箱件数，其余算没填完 %s %s', async (part_name, perUnit, complete) => {
    const raw_values = {
      import_plan: { pending_new: true },
      workbook_quantity: perUnit ? { purchase_basis: 'per_unit_v1' } : {}
    };
    const sections = [
      {
        title: '包材类',
        section_type: 'ACCESSORY',
        lines: [{ ...blankLine('个'), id: 'p1', part_name, unit_consumption: '0.15', raw_values }]
      }
    ];
    vi.mocked(api.fetchBomForEdit).mockResolvedValue({ ...versioned, data: { ...versioned.data, sections } } as never);
    const { vm } = await open(false);
    expect(await vm.persistDraft()).toBe(true);
    const packaging = savedSections().find(section => section.title === '包材类')!;
    expect(Boolean(packaging.lines[0]!.save_unfinished)).toBe(!complete);
  });
});

describe('填一半也能存', () => {
  const half = {
    ...blankLine('米'),
    id: 'half',
    unfinished: true,
    raw_values: {},
    part_name: '织带',
    material_catalog_id: 'webbing',
    material_selection: {
      catalog_version: 'v2',
      template_key: 'TAPE',
      scope: 'BASE',
      processing_state: 'RAW',
      attributes: { color: '黑色' },
      unit_name: '米'
    }
  };
  const openLines = (lines: object[], status = 'PENDING_CONFIRMATION') => {
    const sections = [{ id: 's1', title: '辅料类', section_type: 'FABRIC', calculation_rows: [], lines }];
    vi.mocked(api.fetchBomForEdit).mockResolvedValue({
      ...versioned,
      data: { ...versioned.data, status, sections }
    } as never);
    return open(false);
  };

  it('重新打开接着填：规格没选全算没填完，补全后照常保存', async () => {
    const { vm, auxiliary } = await openLines([half]);
    const line = auxiliary.lines[0]!;
    expect(line).toMatchObject({ never_finished: true, material_selection: { attributes: { color: '黑色' } } });
    expect(vm.missingCounts[vm.sections.indexOf(auxiliary)]).toBe(1);
    await vm.submitVerification();
    expect(vm.problems).toMatchObject([{ place: '辅料类第 1 行「织带」', message: '还缺规格' }]);
    expect(vm.problemsOpen).toBe(true);
    expect(vm.selectedLineIndex).toBe(0);
    expect(api.saveBomDraft).not.toHaveBeenCalled();
    line.material_selection!.attributes.specification = '25mm';
    expect(vm.missingCounts[vm.sections.indexOf(auxiliary)]).toBe(0);
    expect(await vm.persistDraft()).toBe(true);
    const saved = savedSections().find(section => section.title === '辅料类')!.lines[0]!;
    expect(saved.save_unfinished).toBeUndefined();
  });

  it('后端说采购用不了时逐行列出，并跳到第一处', async () => {
    const { vm, auxiliary } = await open();
    const texts = ['辅料类第 1 行「织带」：单位和物料档案的单位不一致', '其他原因'];
    const failure = new AxiosError('bad', 'ERR_BAD_REQUEST', undefined, undefined, {
      status: 400,
      data: { error: { message: texts[0], field_errors: { purchase_lines: texts } } }
    } as never);
    vi.mocked(api.saveBomDraft).mockRejectedValueOnce(failure);
    await vm.submitVerification();
    expect(vm.problems).toEqual([
      {
        sectionIndex: vm.sections.indexOf(auxiliary),
        lineIndex: 0,
        place: '辅料类第 1 行「织带」',
        message: '单位和物料档案的单位不一致'
      },
      { sectionIndex: -1, lineIndex: -1, place: '', message: '其他原因' }
    ]);
    expect(vm.activeSectionIndex).toBe(vm.sections.indexOf(auxiliary));
  });

  it('早先确认的 BOM 有采购用不了的行，打开时在顶部提示，不追着补旧行', async () => {
    vi.mocked(api.fetchBomPurchaseProblems).mockResolvedValue({ b1: ['辅料类第 1 行「织带」：没填用量'] });
    const { vm, wrapper: page, auxiliary } = await openLines([{ ...half, unfinished: false }], 'VERIFIED');
    expect(page.get('[data-testid="purchase-problem-notice"]').attributes('title')).toContain('有 1 行采购用不了');
    expect(vm.missingCounts[vm.sections.indexOf(auxiliary)]).toBe(0);
  });

  it('采购标了有问题的行，顶部写几行，那一行的红点上写原因，点开能看是哪几行', async () => {
    vi.mocked(api.fetchBomPurchaseProblems).mockResolvedValue({});
    vi.mocked(fetchBomPurchaseFlags).mockResolvedValue({
      b1: [{ bom_line_id: 'half-1', message: '辅料类第 1 行「织带」：采购说用量不对。少算了（采购员）' }]
    });
    const { vm, wrapper: page } = await openLines([{ ...half, id: 'half-1', unfinished: false }], 'VERIFIED');
    expect(page.get('[data-testid="purchase-problem-notice"]').attributes('title')).toBe(
      '这张 BOM 采购标了 1 行有问题，改好后重新确认。'
    );
    expect(vm.flagText({ id: 'half-1' })).toBe('采购说用量不对。少算了（采购员）');
    expect(vm.flagText({ id: 'other' })).toBe('');
    vm.showPurchaseNotice();
    expect(vm.problemsTitle).toBe('采购反映的问题');
    expect(vm.problems[0]).toMatchObject({ lineIndex: 0, message: '采购说用量不对。少算了（采购员）' });
  });
});

describe('确认过的 BOM 又改了', () => {
  const changes = [
    {
      kind: 'USAGE',
      component: 'c1',
      bom_line_id: 'l1',
      section: '辅料类',
      name: '织带',
      material: '织带 M6',
      packaging: false,
      before: '每件 1 米',
      after: '每件 2 米'
    }
  ];
  const reasonNeeded = (suggested = '') =>
    new AxiosError('conflict', 'ERR_BAD_REQUEST', undefined, undefined, {
      status: 409,
      data: {
        error: {
          code: 'BOM_CHANGE_REASON_REQUIRED',
          message: '这张 BOM 确认过又改了，请写明为什么改。',
          meta: { changes, suggested_reason: suggested }
        }
      }
    } as never);
  const reasons = () => vi.mocked(api.saveBomDraft).mock.calls.map(call => call[3]?.change_reason);

  it('后端说要写原因才弹框，写完带着原因再确认一次', async () => {
    const { vm } = await open();
    vi.mocked(api.saveBomDraft).mockRejectedValueOnce(reasonNeeded());
    const submitted = vm.submitVerification();
    await vi.waitFor(() => expect(vm.changeRequest?.changes).toEqual(changes));
    expect(vm.changeReason).toBe('');
    vm.changeReason = ' 客户改结构 ';
    vm.answerChangeReason(true);
    await submitted;
    expect(reasons()).toEqual([undefined, '客户改结构']);
    expect(vm.changeRequest).toBeNull();
    expect(vm.changeReason).toBe('');
  });

  it('点取消就不确认，也不报错', async () => {
    const failed = vi.spyOn(ElMessage, 'error');
    const { vm } = await open();
    vi.mocked(api.saveBomDraft).mockRejectedValueOnce(reasonNeeded());
    const submitted = vm.submitVerification();
    await vi.waitFor(() => expect(vm.changeRequest).not.toBeNull());
    vm.answerChangeReason(false);
    await submitted;
    expect(api.saveBomDraft).toHaveBeenCalledTimes(1);
    expect(failed).not.toHaveBeenCalled();
  });

  it('订单改了数量时原因先填好；没确认成功，写过的原因还在', async () => {
    const { vm } = await open();
    vi.mocked(api.saveBomDraft)
      .mockRejectedValueOnce(reasonNeeded('订单数量从 100 改为 120'))
      .mockRejectedValueOnce(new AxiosError('bad', 'ERR_BAD_REQUEST', undefined, undefined, { status: 400 } as never));
    const submitted = vm.submitVerification();
    await vi.waitFor(() => expect(vm.changeReason).toBe('订单数量从 100 改为 120'));
    vm.changeReason = '客户加单';
    vm.answerChangeReason(true);
    await submitted;
    expect(vm.changeReason).toBe('客户加单');
  });
});

describe('整份 BOM 原料自动保存', () => {
  it('草稿超时保留填写，提示核对保存结果，且只提交一次', async () => {
    const warning = vi.spyOn(ElMessage, 'warning');
    const success = vi.spyOn(ElMessage, 'success');
    const { vm, auxiliary } = await open();
    vi.mocked(api.saveBomDraft).mockRejectedValueOnce(new AxiosError('timeout', 'ECONNABORTED'));
    expect(await vm.persistDraft()).toBe(false);
    expect(warning).toHaveBeenCalledWith(expect.stringContaining('保存结果'));
    expect(success).not.toHaveBeenCalled();
    expect(auxiliary.lines[0]?.part_name).toBe('织带');
    expect(api.saveBomDraft).toHaveBeenCalledTimes(1);
  });

  it.each(['VERIFIED', 'PENDING_CONFIRMATION'])('未收到确认答复时只读核对 %s，保留当前填写', async status => {
    const warning = vi.spyOn(ElMessage, 'warning');
    const { vm, auxiliary } = await open();
    vi.mocked(api.fetchBomForEdit).mockResolvedValueOnce({ data: { ...versioned.data, status }, etag: 'v2' } as never);
    vi.mocked(api.saveBomDraft).mockRejectedValueOnce(new AxiosError('timeout', 'ECONNABORTED'));
    await vm.submitVerification();
    expect(api.fetchBomForEdit).toHaveBeenCalledTimes(2);
    expect(warning).toHaveBeenCalledWith(
      expect.stringContaining(status === 'VERIFIED' ? '服务器上的 BOM 已确认' : '确认结果')
    );
    expect(auxiliary.lines[0]?.part_name).toBe('织带');
    expect(api.saveBomDraft).toHaveBeenCalledTimes(1);
  });

  it.each([true, false])(
    '面料及部位 BOM 读取空管材分区（接口含分区：%s）后可保存，回读不会再插入空行',
    async includeEmptyTube => {
      const sections = [
        ...(includeEmptyTube ? [{ id: 'tube', title: '管材类', section_type: 'PROFILE', lines: [] }] : []),
        {
          id: 'fabric-section',
          title: '面料类',
          section_type: 'FABRIC',
          lines: [
            {
              ...blankLine('米'),
              id: 'fabric',
              part_name: '面布',
              material: '涤纶',
              specification: '600D',
              unit_consumption: '1',
              source_inventory_material_id: 'raw-fabric'
            }
          ]
        },
        {
          id: 'cutting-section',
          title: '裁剪明细',
          section_type: 'FABRIC',
          lines: [
            { ...blankLine('个'), id: 'part', part_name: '床面', component_kind: 'SEWN_PART', parts_per_product: 1 },
            {
              ...blankLine('片'),
              id: 'piece',
              part_name: '床面布片',
              component_kind: 'CUT_PIECE',
              parent_part_id: 'part',
              pieces_per_part: 2,
              fabric_source_line_id: 'fabric',
              specification: '50*40cm'
            }
          ]
        }
      ];
      vi.mocked(api.fetchBomForEdit).mockResolvedValue({
        ...versioned,
        data: { ...versioned.data, sections }
      } as never);
      const { vm } = await open(false);
      expect(vm.sections.find(section => section.title === '管材类')!.lines).toHaveLength(0);
      // 前轮已保存的 typed 行可保持原身份调整目标量，不强制补绑目录。
      vm.sections.find(section => section.title === '裁剪明细')!.lines[0]!.parts_per_product = 2;
      expect(await vm.persistDraft()).toBe(true);
      expect(await vm.persistDraft()).toBe(true);
      expect(api.saveBomDraft).toHaveBeenCalledTimes(2);
      for (const [, submitted] of vi.mocked(api.saveBomDraft).mock.calls) {
        expect(submitted.find(section => section.title === '管材类')!.lines).toHaveLength(0);
        expect(submitted.flatMap(section => section.lines)).toHaveLength(3);
        expect(submitted.find(section => section.title === '裁剪明细')!.lines[0]).toMatchObject({
          parts_per_product: 2
        });
        expect(submitted.find(section => section.title === '裁剪明细')!.lines[0]!.material_catalog_id).toBeFalsy();
        expect(submitted.find(section => section.title === '裁剪明细')!.lines[1]).toMatchObject({
          parent_part_id: 'part',
          fabric_source_line_id: 'fabric',
          pieces_per_part: 2,
          specification: '50*40cm'
        });
      }
    }
  );

  it('已有 ID 的旧 blank 行改成部位也必须选档案，不能借历史 ID 豁免', async () => {
    vi.mocked(api.fetchBomForEdit).mockResolvedValue({
      ...versioned,
      data: {
        ...versioned.data,
        sections: [
          {
            id: 'cut-section',
            title: '裁剪明细',
            section_type: 'FABRIC',
            calculation_rows: [],
            lines: [{ ...blankLine('套'), id: 'old-blank', part_name: '旧裁片' }]
          }
        ]
      }
    } as never);
    const { vm } = await open(false);
    const line = vm.sections.find(section => section.title === '裁剪明细')!.lines[0]!;
    Object.assign(line, { component_kind: 'SEWN_PART', parts_per_product: 1, unit: '个' });
    await vm.submitVerification();
    expect(vm.problems.map(item => item.message)).toEqual(['请选择已有的部位或裁片档案。']);
    expect(api.saveBomDraft).not.toHaveBeenCalled();
  });

  it('空管材分区主动新增时仍默认根与自动余量；还没选品名也能存草稿，填的内容一起存下', async () => {
    const notify = vi.spyOn(ElMessage, 'success');
    try {
      const { vm } = await open(false);
      vm.activeSectionIndex = vm.sections.findIndex(section => section.title === '管材类');
      vm.addCatalogLine();
      const line = vm.sections[vm.activeSectionIndex]!.lines[0]!;
      expect(line).toMatchObject({ unit: '根', purchase_allowance_mode: 'AUTO' });
      line.length_value = '500';
      expect(await vm.persistDraft()).toBe(true);
      expect(notify).toHaveBeenCalledWith('BOM 草稿已保存，还有 1 行没填完，确认前补上就行。');
      expect(savedSections()[0]!.lines[0]).toMatchObject({ length_value: '500', save_unfinished: true });
      expect(line.save_unfinished).toBeUndefined();
    } finally {
      notify.mockRestore();
    }
  });

  it('新建面料与复用空白行默认米，连续新增面料也使用米且不改原行', async () => {
    const { vm, auxiliary } = await open();
    vm.activeSectionIndex = vm.sections.findIndex(section => section.title === '面料类');
    const fabric = vm.sections[vm.activeSectionIndex]!;
    vm.addCatalogLine();
    expect(fabric.lines[0]!.unit).toBe('米');
    fabric.lines[0]!.unit = '';
    vm.addCatalogLine();
    expect(fabric.lines).toHaveLength(1);
    expect(fabric.lines[0]!.unit).toBe('米');
    const current = { ...vm.blankLine('码'), part_name: '旧面料', unit_consumption: '2.5' };
    const next = vm.followingLineDraft(fabric, current);
    expect(next).toMatchObject({ unit: '米', part_name: '', unit_consumption: '' });
    expect(current).toMatchObject({ unit: '码', part_name: '旧面料', unit_consumption: '2.5' });
    expect(vm.followingLineDraft(auxiliary, current).unit).toBe('码');
    expect(api.saveBomDraft).not.toHaveBeenCalled();
  });

  it('未重选的历史目录面料保存保留原单位和单耗，不改快照', async () => {
    const { vm } = await open();
    const fabric = vm.sections.find(section => section.title === '面料类')!;
    const snapshot = {
      schema_version: 1 as const,
      catalog_id: 'fabric-a',
      catalog_version: 'old',
      category_key: 'FABRIC',
      template_key: 'FABRIC',
      name: '旧面料',
      scope: 'BASE' as const,
      processing_state: 'RAW' as const,
      processing_stage: 'RAW',
      display_name: '旧面料 / 码',
      attributes: { material: '涤纶' },
      unit_id: 'yard',
      unit_name: '码'
    };
    fabric.lines.push({
      ...vm.blankLine('码'),
      id: 'saved-fabric',
      material_catalog_id: 'fabric-a',
      material_selection_snapshot: snapshot,
      part_name: '旧面料',
      unit_consumption: '2.5'
    });
    expect(await vm.persistDraft()).toBe(true);
    const submitted = vi.mocked(api.saveBomDraft).mock.calls[0]![1].find(section => section.title === '面料类')!
      .lines[0]!;
    expect(submitted).toMatchObject({ unit: '码', unit_consumption: '2.5', material_selection_snapshot: snapshot });
    expect(snapshot.unit_name).toBe('码');
  });

  it.each([
    [412, '原料品名选项已变化，请刷新该品名后重选；BOM草稿仍保留。', '原料品名选项已变化'],
    [412, '数据已被其他人修改，请刷新后重试。', '该 BOM 的版本已更新'],
    [428, '请选择带内容版本的原料品名。', '请选择带内容版本的原料品名'],
    [428, '修改请求必须携带 If-Match。', '版本信息']
  ])('版本错误%s按真实服务端原因显示且保留草稿：%s', async (status, message, expected) => {
    const notify = vi.spyOn(ElMessage, 'error');
    vi.mocked(api.previewBomMaterialSave).mockRejectedValueOnce(
      Object.assign(new AxiosError(message), {
        response: {
          status,
          data: {
            error: { code: status === 412 ? 'PRECONDITION_FAILED' : 'PRECONDITION_REQUIRED', message, field_errors: {} }
          }
        }
      })
    );
    const { vm, auxiliary } = await open();
    expect(await vm.persistDraft()).toBe(false);
    expect(notify).toHaveBeenLastCalledWith(expect.stringContaining(expected));
    expect(auxiliary.lines[0]!.part_name).toBe('织带');
    expect(api.saveBomDraft).not.toHaveBeenCalled();
    expect(api.previewBomMaterialSave).toHaveBeenCalledTimes(1);
    notify.mockRestore();
  });
  it('全部匹配时先预检，再直接保存，不调用旧确认接口', async () => {
    const { vm } = await open();
    expect(await vm.persistDraft()).toBe(true);
    expect(api.previewBomMaterialSave).toHaveBeenCalledWith('b1', expect.any(Array), 'v1', { intent: 'draft' });
    expect(api.saveBomDraft).toHaveBeenCalledWith('b1', expect.any(Array), 'v1', { intent: 'draft' });
    expect(vi.mocked(api.previewBomMaterialSave).mock.invocationCallOrder[0]).toBeLessThan(
      vi.mocked(api.saveBomDraft).mock.invocationCallOrder[0]!
    );
    expect(api.verifyBom).not.toHaveBeenCalled();
  });

  it('仅有确认权限时只确认已保存 BOM，不预检新增或提交编辑内容', async () => {
    permissions.editable = false;
    vi.mocked(api.verifyBom).mockResolvedValue({
      ...versioned,
      data: { ...versioned.data, status: 'VERIFIED' }
    } as never);
    const { vm } = await open();
    vm.quantityReason = '核对数量';
    await vm.submitVerification();
    expect(api.verifyBom).toHaveBeenCalledWith('b1', '核对数量', 'v1', '');
    expect(api.previewBomMaterialSave).not.toHaveBeenCalled();
    expect(api.saveBomDraft).not.toHaveBeenCalled();
  });

  it('需要新增时自动携带预检令牌保存，不再弹出确认清单', async () => {
    vi.mocked(api.previewBomMaterialSave).mockResolvedValue(additions);
    const { wrapper: page, vm } = await open();
    expect(await vm.persistDraft()).toBe(true);
    await flushPromises();
    expect(page.find('[data-testid="bom-material-save-preview"]').exists()).toBe(false);
    expect(api.saveBomDraft).toHaveBeenCalledTimes(1);
    expect(api.saveBomDraft).toHaveBeenCalledWith('b1', expect.any(Array), 'v1', {
      intent: 'draft',
      confirmation_token: 'token-1'
    });
  });

  it('确认 BOM 使用同一份预检参数和令牌进行一次原子 PATCH', async () => {
    vi.mocked(api.previewBomMaterialSave).mockResolvedValue(additions);
    const { vm } = await open();
    vm.quantityReason = '数量核对说明';
    await vm.submitVerification();
    const previewSections = vi.mocked(api.previewBomMaterialSave).mock.calls[0]![1];
    expect(api.saveBomDraft).toHaveBeenCalledTimes(1);
    expect(api.saveBomDraft).toHaveBeenCalledWith('b1', previewSections, 'v1', {
      intent: 'verify',
      quantity_confirmation_reason: '数量核对说明',
      confirmation_token: 'token-1'
    });
    expect(api.verifyBom).not.toHaveBeenCalled();
  });

  it.each(['empty', 'normal'] as const)(
    '确认 BOM 遇到%s来源面料快照时继承可用属性并正常预检保存',
    async snapshotKind => {
      const { vm } = await open();
      const fabric = vm.sections.find(section => section.title === '面料类')!;
      const cutting = vm.sections.find(section => section.title === '裁剪明细')!;
      const snapshot =
        snapshotKind === 'empty'
          ? {}
          : {
              schema_version: 1,
              catalog_id: 'fabric-catalog',
              catalog_version: 'v1',
              category_key: 'FABRIC',
              template_key: 'FABRIC',
              name: '网布',
              scope: 'BASE',
              processing_state: 'RAW',
              processing_stage: 'RAW',
              display_name: '网布',
              attributes: { material: '快照涤纶', width: '1.6', color: '快照蓝色', fabric_spec: '600D' },
              unit_id: 'meter',
              unit_name: '米'
            };
      // 旧面料可能已没有目录关联，接口仍返回空对象快照。
      fabric.lines.push({
        ...vm.blankLine('米'),
        id: 'saved-fabric',
        part_name: '网布',
        material: '旧字段涤纶',
        specification: '600D',
        fabric_width: '1.5',
        fabric_color_name: '旧字段黑色',
        unit_consumption: '1.5',
        material_selection_snapshot: snapshot as never
      });
      cutting.lines.push({
        ...vm.blankLine('套'),
        id: 'saved-cutting',
        part_name: '外袋',
        fabric_source_line_id: 'saved-fabric',
        cutting_pieces_per_set: 2,
        cutting_sets_per_product: 1
      });
      vm.quantityReason = '确认用料';

      await vm.submitVerification();

      expect(api.previewBomMaterialSave).toHaveBeenCalledTimes(1);
      expect(api.saveBomDraft).toHaveBeenCalledTimes(1);
      const previewSections = vi.mocked(api.previewBomMaterialSave).mock.calls[0]![1];
      expect(api.saveBomDraft).toHaveBeenCalledWith('b1', previewSections, 'v1', {
        intent: 'verify',
        quantity_confirmation_reason: '确认用料'
      });
      expect(previewSections.find(section => section.title === '裁剪明细')!.lines[0]).toMatchObject({
        fabric_source_line_id: 'saved-fabric',
        specification: '600D',
        material: snapshotKind === 'empty' ? '旧字段涤纶' : '快照涤纶',
        fabric_width: snapshotKind === 'empty' ? '1.5' : '1.6',
        cutting_color: snapshotKind === 'empty' ? '旧字段黑色' : '快照蓝色'
      });
      expect(
        previewSections.find(section => section.title === '面料类')!.lines[0]!.material_selection_snapshot
      ).toEqual(snapshot);
      expect(api.verifyBom).not.toHaveBeenCalled();
    }
  );

  it('确认 BOM 时来源面料已丢失仍提示重新选择，不预检、不保存', async () => {
    const notify = vi.spyOn(ElMessage, 'warning');
    try {
      const { vm } = await open();
      const cutting = vm.sections.find(section => section.title === '裁剪明细')!;
      cutting.lines.push({
        ...vm.blankLine('套'),
        id: 'saved-cutting',
        part_name: '外袋',
        fabric_source_line_id: 'deleted-fabric',
        material: '旧材质',
        specification: '600D',
        cutting_color: '旧颜色',
        cutting_pieces_per_set: 2,
        cutting_sets_per_product: 1
      });

      await vm.submitVerification();

      expect(vm.problems.map(item => item.message)).toEqual(['请选择当前 BOM 中的来源面料。']);
      expect(notify).not.toHaveBeenCalled();
      expect(api.previewBomMaterialSave).not.toHaveBeenCalled();
      expect(api.saveBomDraft).not.toHaveBeenCalled();
      expect(api.verifyBom).not.toHaveBeenCalled();
      expect(cutting.lines[0]!.fabric_source_line_id).toBe('deleted-fabric');
    } finally {
      notify.mockRestore();
    }
  });

  it('确认 BOM 时目录裁片缺少属性对象仍提示补齐，不补造属性或提交保存', async () => {
    const notify = vi.spyOn(ElMessage, 'warning');
    try {
      const { vm } = await open();
      const fabric = vm.sections.find(section => section.title === '面料类')!;
      const cutting = vm.sections.find(section => section.title === '裁剪明细')!;
      fabric.lines.push({
        ...vm.blankLine('米'),
        id: 'saved-fabric',
        part_name: '网布',
        material: '涤纶',
        specification: '600D',
        fabric_width: '1.5',
        fabric_color_name: '黑色',
        unit_consumption: '1.5'
      });
      cutting.lines.push({
        ...vm.blankLine('套'),
        id: 'saved-cutting',
        part_name: '外袋',
        fabric_source_line_id: 'saved-fabric',
        cutting_pieces_per_set: 2,
        cutting_sets_per_product: 1,
        material_catalog_id: 'cutting-catalog',
        material_selection: { catalog_version: 'v1', scope: 'BASE', processing_state: 'PROCESSED' } as never
      });

      await vm.submitVerification();

      expect(vm.problems.map(item => item.message)).toEqual(['请选择具体属性和本次数量单位。']);
      expect(notify).not.toHaveBeenCalled();
      expect(cutting.lines[0]!.material_selection?.attributes).toBeUndefined();
      expect(api.previewBomMaterialSave).not.toHaveBeenCalled();
      expect(api.saveBomDraft).not.toHaveBeenCalled();
      expect(api.verifyBom).not.toHaveBeenCalled();
    } finally {
      notify.mockRestore();
    }
  });

  it('新增清单缺少令牌时仍停止保存，不绕过服务端确认凭据', async () => {
    vi.mocked(api.previewBomMaterialSave).mockResolvedValue({ ...additions, confirmation_token: null });
    const { vm } = await open();
    expect(await vm.persistDraft()).toBe(false);
    expect(api.saveBomDraft).not.toHaveBeenCalled();
  });

  it('预检失败时不保存，不覆盖页面行', async () => {
    vi.mocked(api.previewBomMaterialSave).mockRejectedValueOnce(new Error('预检失败'));
    const { vm, auxiliary } = await open();
    expect(await vm.persistDraft()).toBe(false);
    expect(auxiliary.lines[0]!.part_name).toBe('织带');
    expect(api.saveBomDraft).not.toHaveBeenCalled();
  });

  it('自动保存冲突时保留页面输入，不自动重试；用户重试时重新预检', async () => {
    vi.mocked(api.previewBomMaterialSave).mockResolvedValue(additions);
    vi.mocked(api.saveBomDraft).mockRejectedValueOnce(
      Object.assign(new AxiosError('新增清单已变化'), {
        response: { status: 409, data: { error: { message: '新增清单已变化，请重新检查。' } } }
      })
    );
    const { vm, auxiliary } = await open();
    expect(await vm.persistDraft()).toBe(false);
    await flushPromises();
    expect(auxiliary.lines[0]!.part_name).toBe('织带');
    expect(api.saveBomDraft).toHaveBeenCalledTimes(1);
    expect(api.previewBomMaterialSave).toHaveBeenCalledTimes(1);
    expect(await vm.persistDraft()).toBe(true);
    expect(api.previewBomMaterialSave).toHaveBeenCalledTimes(2);
    expect(api.saveBomDraft).toHaveBeenCalledTimes(2);
  });

  it('预检期间编辑内容变化时取消此次保存，保留新输入', async () => {
    let finish!: (value: typeof additions) => void;
    vi.mocked(api.previewBomMaterialSave).mockReturnValueOnce(
      new Promise(resolve => {
        finish = resolve;
      })
    );
    const { vm, auxiliary } = await open();
    const saving = vm.persistDraft();
    await vi.waitFor(() => expect(api.previewBomMaterialSave).toHaveBeenCalled());
    auxiliary.lines[0]!.notes = '刚刚补充';
    finish(additions);
    expect(await saving).toBe(false);
    expect(auxiliary.lines[0]!.notes).toBe('刚刚补充');
    expect(api.saveBomDraft).not.toHaveBeenCalled();
  });
});
