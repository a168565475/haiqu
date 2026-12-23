import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createPinia } from 'pinia';
import ElementPlus, { ElMessageBox, ElUpload } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/purchaseOrders';
import { purchaseSheetPageStatus } from '@/composables/purchaseSheetPageStatus';
import PurchaseSheetPublishConfirm from '@/components/procurement/PurchaseSheetPublishConfirm.vue';
import type {
  PurchaseSheetPreview,
  SupplierPurchaseSheet,
  SupplierPurchaseSheetContent,
  SupplierPurchaseSheetLine
} from '@/types/purchaseOrder';
import SheetEditor from './index.vue';
import { money } from './sheet-text';

const state = vi.hoisted(() => ({
  permission: vi.fn(),
  push: vi.fn(),
  replace: vi.fn(),
  route: { params: { id: 'sheet-1' }, query: {} as Record<string, string> }
}));
vi.mock('vue-router', () => ({
  useRouter: () => ({ push: state.push, replace: state.replace }),
  useRoute: () => state.route
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { is_superuser: false },
    moduleCan: state.permission,
    hasPermission: state.permission
  })
}));
vi.mock('@/api/purchaseOrders', async original => ({
  ...(await original<typeof import('@/api/purchaseOrders')>()),
  fetchSupplierPurchaseSheet: vi.fn(),
  fetchSupplierPurchaseSheetPreview: vi.fn(),
  saveSupplierPurchaseSheetDisplay: vi.fn(),
  saveSupplierPurchaseSheet: vi.fn(),
  publishSupplierPurchaseSheet: vi.fn(),
  downloadSupplierPurchaseSheetXlsx: vi.fn(),
  createSupplierPurchaseSheetVersion: vi.fn(),
  uploadSupplierPurchaseSheetSealImage: vi.fn(),
  deleteSupplierPurchaseSheetSealImage: vi.fn()
}));

type Status = SupplierPurchaseSheet['status'];
interface SheetOverrides extends Partial<Omit<SupplierPurchaseSheet, 'content_snapshot'>> {
  content?: Partial<SupplierPurchaseSheetContent>;
}

const httpError = (status: number, detail = '') => ({
  isAxiosError: true,
  response: { status, data: detail ? { detail } : {} }
});
const line = (overrides: Partial<SupplierPurchaseSheetLine> = {}) =>
  ({
    source_purchase_order_line_id: 'line-1',
    product_name: '',
    product_specification: '',
    part_name: '半通',
    specification: '',
    material: '',
    quantity: '2',
    unit: '只',
    unit_price: '5',
    amount: '10',
    delivery_date: '',
    remark: '',
    ...overrides
  }) as SupplierPurchaseSheetLine;

function makeSheet({ content, ...overrides }: SheetOverrides = {}): SupplierPurchaseSheet {
  const party = { address: '', phone: '', contact: '' };
  return {
    id: 'sheet-1',
    series_id: 'series-1',
    purchase_order_id: 'order-1',
    sheet_number: 'CG-1',
    version_number: 1,
    status: 'DRAFT',
    template_code: 'FABRIC',
    template_name: '采购合同',
    supplier_name_snapshot: '乙方',
    total_amount: '10',
    line_images: [],
    seal_image: null,
    updated_at: '',
    content_snapshot: {
      title: '采购合同',
      buyer: { ...party, name: '甲方' },
      seller: { ...party, name: '乙方' },
      order: { sales_order_number: '', production_task_number: '' },
      settlement_mode: 'NORMAL',
      quality_standards: [],
      show_image: false,
      lines: [line()],
      ...content
    },
    ...overrides
  } as unknown as SupplierPurchaseSheet;
}

/** 三列三行的合同：D 列和第 3 行是隐藏的 */
function makePreview(display: Record<string, string> = {}): PurchaseSheetPreview {
  const cell = (address: string, value: string, formatted = value) => ({
    address,
    rowspan: 1,
    colspan: 1,
    editable: true,
    editValue: display[address] ?? value,
    runs: [{ text: display[address] ?? formatted, style: {} }],
    style: {}
  });
  return {
    columns: [80, 80, 80, 0],
    width: 240,
    height: 65,
    images: [],
    margins: { top: 5, left: 5, right: 5, bottom: 5 },
    terms: {},
    rows: [
      {
        height: 35,
        cells: [cell('A1', '品名'), { ...cell('B1', ''), colspan: 2 }, { ...cell('D1', '隐藏列'), editable: false }]
      },
      {
        height: 30,
        cells: [
          cell('A2', '10', '10.00 元'),
          cell('B2', '10', '10.00'),
          cell('C2', '单据备注'),
          { ...cell('D2', ''), editable: false }
        ]
      },
      { height: 0, cells: [{ ...cell('A3', '隐藏行'), colspan: 4, editable: false }] }
    ]
  };
}

let wrapper: VueWrapper;
async function render(sheet = makeSheet(), preview = makePreview(sheet.content_snapshot.display_cells)) {
  vi.mocked(api.fetchSupplierPurchaseSheet).mockResolvedValue({ data: sheet, etag: 'v1' });
  vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockResolvedValue(preview);
  return open();
}
async function open() {
  wrapper = mount(SheetEditor, { global: { plugins: [ElementPlus, createPinia()] } });
  await flushPromises();
}

/** 接口保存成功后的返回 */
function willSave(
  sheet: SupplierPurchaseSheet,
  etag: string,
  preview = makePreview(sheet.content_snapshot.display_cells)
) {
  vi.mocked(api.saveSupplierPurchaseSheetDisplay).mockResolvedValueOnce({ data: sheet, etag });
  vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockResolvedValue(preview);
}

const save = '[data-testid="sheet-display-save"]';
const cancel = '[data-testid="sheet-display-cancel"]';
const restore = '[data-testid="sheet-display-restore"]';
const preview = '[data-testid="sheet-preview"]';
const cell = (address: string) => wrapper.get<HTMLTextAreaElement>(`[aria-label="编辑 ${address}"]`);
const button = (text: string) =>
  wrapper.findAll<HTMLButtonElement>('button').find(item => item.text().trim() === text)!;
const disabled = (selector: string) => wrapper.get<HTMLButtonElement>(selector).element.disabled;
async function click(target: string) {
  await wrapper.get(target).trigger('click');
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  state.permission.mockReturnValue(true);
  state.route.query = {};
});
afterEach(() => {
  wrapper?.unmount();
  document.body.innerHTML = '';
  vi.restoreAllMocks();
});

describe('合同原格填写', () => {
  it.each(['FABRIC', 'GENERIC'])('%s 一打开就能填，只有实际修改才启用保存和取消、锁住其他操作', async code => {
    await render(makeSheet({ template_code: code }));
    const assertActions = (changed: boolean) => {
      expect(disabled(save)).toBe(!changed);
      expect(disabled(cancel)).toBe(!changed);
      for (const label of ['返回列表', '导出 Excel', '发布']) {
        expect(button(label).element.disabled).toBe(changed);
      }
    };
    expect(wrapper.findAll('td textarea')).toHaveLength(5);
    expect(wrapper.get('[data-cell="B1"]').attributes('colspan')).toBe('2');
    expect(wrapper.get<HTMLElement>('tbody tr:last-child').element.style.visibility).toBe('collapse');
    expect(wrapper.get<HTMLElement>('col:last-child').element.style.visibility).toBe('collapse');
    expect(wrapper.get('td[data-cell="A2"]').text()).toBe('10.00 元');
    expect(cell('A2').element.value).toBe('10');
    assertActions(false);
    await cell('A2').setValue('9');
    assertActions(true);
    await cell('A2').setValue('10');
    assertActions(false);
    await cell('B1').setValue('空白的合并格也可填写');
    await cell('A2').setValue('按实物结算');
    assertActions(true);
    await click(cancel);
    expect(cell('A2').element.value).toBe('10');
    expect(cell('B1').element.value).toBe('');
    assertActions(false);
    expect(api.saveSupplierPurchaseSheetDisplay).not.toHaveBeenCalled();
    expect(api.fetchSupplierPurchaseSheetPreview).toHaveBeenCalledExactlyOnceWith('sheet-1');
  });

  it('金额、合计、留空及多行文字按原文保存，采购记录金额不变', async () => {
    await render(makeSheet({ content: { display_cells: { C2: '单据备注' } } }));
    const changes = { A1: '', B1: '  分两批\n到货  ', A2: '=待确认', B2: '协商价 80 元整', C2: '单据备注' };
    willSave(makeSheet({ content: { display_cells: changes } }), 'v2');
    for (const address of ['A1', 'A2', 'B1', 'B2'] as const) await cell(address).setValue(changes[address]);
    await click(save);
    expect(api.saveSupplierPurchaseSheetDisplay).toHaveBeenCalledExactlyOnceWith('sheet-1', changes, 'v1');
    expect(api.fetchSupplierPurchaseSheetPreview).toHaveBeenCalledTimes(2);
    expect(cell('B1').element.value).toBe(changes.B1);
    expect(cell('B2').element.value).toBe(changes.B2);
    expect(wrapper.get('header').text()).toContain('¥10.00（共 1 项明细）');
    expect(disabled(save)).toBe(true);
    await cell('B2').setValue('调整刚保存的合计');
    expect(disabled(save)).toBe(false);
    await click(cancel);
    expect(cell('B2').element.value).toBe(changes.B2);
    expect(api.saveSupplierPurchaseSheet).not.toHaveBeenCalled();
  });

  it('版本冲突保留原输入，取消后取得最新版本', async () => {
    await render();
    vi.mocked(api.saveSupplierPurchaseSheetDisplay).mockRejectedValueOnce(httpError(412));
    await cell('A1').setValue('仍在这里');
    await click(save);
    expect(cell('A1').element.value).toBe('仍在这里');
    expect(wrapper.get('[role="alert"]').text()).toContain('当前输入已保留');
    expect(disabled(save)).toBe(true);
    const newer = { A1: '另一版本' };
    vi.mocked(api.fetchSupplierPurchaseSheet).mockResolvedValue({
      data: makeSheet({ content: { display_cells: newer } }),
      etag: 'v2'
    });
    vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockResolvedValue(makePreview(newer));
    await click(cancel);
    expect(cell('A1').element.value).toBe('另一版本');
    expect(disabled(save)).toBe(true);
    expect(api.fetchSupplierPurchaseSheet).toHaveBeenCalledTimes(2);

    const revised = { A1: '看过新版后填写' };
    willSave(makeSheet({ content: { display_cells: revised } }), 'v3');
    await cell('A1').setValue(revised.A1);
    await click(save);
    expect(api.saveSupplierPurchaseSheetDisplay).toHaveBeenLastCalledWith('sheet-1', revised, 'v2');
    expect(cell('A1').element.value).toBe(revised.A1);
  });

  it('仅已手填的格子可还原，可撤销或取消整次编辑，保存只移除所选地址', async () => {
    await render(makeSheet({ content: { display_cells: { B2: '手填合计', C2: '' } } }));
    await cell('A1').trigger('focus');
    expect(wrapper.find(restore).exists()).toBe(false);
    await cell('B2').trigger('focus');
    expect(wrapper.get(restore).text()).toBe('恢复此格原值');
    await cell('B2').setValue('修改中的合计');
    await click(restore);
    expect(cell('B2').attributes('placeholder')).toContain('保存后');
    expect(cell('B2').element.value).toBe('');
    expect(wrapper.get(restore).text()).toBe('撤销还原');
    await click(restore);
    expect(cell('B2').element.value).toBe('修改中的合计');
    await click(restore);
    await click(cancel);
    expect(cell('B2').element.value).toBe('手填合计');
    expect(api.saveSupplierPurchaseSheetDisplay).not.toHaveBeenCalled();

    await cell('C2').trigger('focus');
    expect(wrapper.get(restore).text()).toBe('恢复此格原值');
    await cell('B2').trigger('focus');
    await click(restore);
    await cell('A1').setValue('另一个改动');
    expect(api.fetchSupplierPurchaseSheetPreview).toHaveBeenCalledTimes(1);
    const kept = { A1: '另一个改动', C2: '' };
    willSave(makeSheet({ content: { display_cells: kept } }), 'v2');
    await click(save);
    expect(api.saveSupplierPurchaseSheetDisplay).toHaveBeenCalledExactlyOnceWith('sheet-1', kept, 'v1');
    expect(cell('B2').element.value).toBe('10');
  });

  it('预览尚未生成时不能填写或保存', async () => {
    vi.mocked(api.fetchSupplierPurchaseSheet).mockResolvedValue({ data: makeSheet(), etag: 'v1' });
    let complete!: (value: PurchaseSheetPreview) => void;
    vi.mocked(api.fetchSupplierPurchaseSheetPreview).mockReturnValueOnce(
      new Promise(resolve => {
        complete = resolve;
      })
    );
    await open();
    expect(wrapper.get(preview).attributes('aria-busy')).toBe('true');
    expect(wrapper.find('td textarea').exists()).toBe(false);
    expect(disabled(save)).toBe(true);
    expect(disabled(cancel)).toBe(true);
    complete(makePreview());
    await flushPromises();
    expect(wrapper.get(preview).attributes('aria-busy')).toBe('false');
    expect(wrapper.find('td textarea').exists()).toBe(true);
    expect(disabled(save)).toBe(true);
  });

  it('预览失败显示原始错误，可重试并直接填写', async () => {
    vi.mocked(api.fetchSupplierPurchaseSheet).mockResolvedValue({ data: makeSheet(), etag: 'v1' });
    vi.mocked(api.fetchSupplierPurchaseSheetPreview)
      .mockRejectedValueOnce(httpError(400, '采购日期不能为空'))
      .mockResolvedValue(makePreview());
    await open();
    expect(wrapper.get(`${preview} [role="alert"]`).text()).toContain('采购日期不能为空');
    expect(wrapper.find('td textarea').exists()).toBe(false);
    await click(`${preview} button`);
    expect(api.fetchSupplierPurchaseSheetPreview).toHaveBeenCalledTimes(2);
    expect(wrapper.find(`${preview} [role="alert"]`).exists()).toBe(false);
    expect(cell('A1').element.value).toBe('品名');
    await cell('A1').setValue('重试后填写');
    expect(disabled(save)).toBe(false);
  });

  it.each(['STANDARD', 'PACKAGING'] as const)('无%s编辑权限的草稿仍可查看表格，不能编辑', async scope => {
    state.permission.mockReturnValue(false);
    await render(makeSheet({ purchase_scope: scope }));
    expect(wrapper.get('td[data-cell="A1"]').text()).toBe('品名');
    for (const selector of ['td textarea', save, cancel]) expect(wrapper.find(selector).exists()).toBe(false);
    expect(button('发布').element.disabled).toBe(true);
  });
});

describe('导出、发布和新版本', () => {
  it('正常导出和发布直接使用当前版本，发布后只读', async () => {
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    URL.createObjectURL = () => 'blob:sheet';
    URL.revokeObjectURL = () => {};
    await render();
    vi.mocked(api.downloadSupplierPurchaseSheetXlsx).mockResolvedValue(new Blob());
    await button('导出 Excel').trigger('click');
    await flushPromises();
    expect(api.downloadSupplierPurchaseSheetXlsx).toHaveBeenCalledExactlyOnceWith('sheet-1');

    await button('发布').trigger('click');
    vi.mocked(api.publishSupplierPurchaseSheet).mockResolvedValue({
      data: makeSheet({ status: 'PUBLISHED' }),
      etag: 'v2'
    });
    wrapper.getComponent(PurchaseSheetPublishConfirm).vm.$emit('confirm');
    await flushPromises();
    expect(api.publishSupplierPurchaseSheet).toHaveBeenCalledExactlyOnceWith('sheet-1', 'v1');
    for (const selector of ['td textarea', save, cancel]) expect(wrapper.find(selector).exists()).toBe(false);
    expect(wrapper.get('td[data-cell="A2"]').text()).toBe('10.00 元');
    expect(wrapper.text()).toContain('正式内容已锁定');
    expect(api.saveSupplierPurchaseSheetDisplay).not.toHaveBeenCalled();
    expect(purchaseSheetPageStatus.value).toEqual({ id: 'sheet-1', status: 'PUBLISHED' });
  });

  it.each([
    [412, true],
    [403, true],
    [500, false]
  ])('发布返回 %s 时，禁止再次确认为 %s', async (status, blocked) => {
    await render();
    await button('发布').trigger('click');
    vi.mocked(api.publishSupplierPurchaseSheet).mockRejectedValue(httpError(status, '服务说明'));
    const dialog = () => wrapper.getComponent(PurchaseSheetPublishConfirm);
    dialog().vm.$emit('confirm');
    await flushPromises();
    expect(dialog().props('modelValue')).toBe(true);
    expect(dialog().props('error')).toBe(status === 412 ? '采购表已被其他人修改，请刷新后再编辑。' : '服务说明');
    expect(dialog().props('blocked')).toBe(blocked);
    dialog().vm.$emit('confirm');
    await flushPromises();
    expect(api.publishSupplierPurchaseSheet).toHaveBeenCalledTimes(blocked ? 1 : 2);
  });

  it('已发布的采购表创建新版本后打开新草稿', async () => {
    await render(makeSheet({ status: 'PUBLISHED' }));
    vi.mocked(api.createSupplierPurchaseSheetVersion).mockResolvedValue({
      data: makeSheet({ id: 'sheet-2', version_number: 2 }),
      etag: 'v1'
    });
    await button('创建新版本').trigger('click');
    await flushPromises();
    expect(api.createSupplierPurchaseSheetVersion).toHaveBeenCalledExactlyOnceWith('sheet-1', 'v1');
    expect(state.replace).toHaveBeenCalledWith({
      name: 'supplier-purchase-sheet-editor',
      params: { id: 'sheet-2' }
    });
    expect(api.fetchSupplierPurchaseSheet).toHaveBeenCalledTimes(2);
  });

  it('返回列表时，包材保留本批来源，其他按采购订单筛选', async () => {
    state.route.query = { batch_session_id: 'session-1' };
    await render(makeSheet({ purchase_scope: 'PACKAGING' }));
    await button('返回列表').trigger('click');
    expect(state.push).toHaveBeenLastCalledWith({
      name: 'supplier-purchase-sheets',
      query: { batch_session_id: 'session-1', purchase_scope: 'PACKAGING' }
    });
    wrapper.unmount();
    await render();
    await button('返回列表').trigger('click');
    expect(state.push).toHaveBeenLastCalledWith({
      name: 'supplier-purchase-sheets',
      query: { purchase_order_id: 'order-1' }
    });
  });
});

describe('盖章和图片', () => {
  const uploads = () =>
    wrapper
      .get('[data-testid="sheet-images"]')
      .findAll<HTMLButtonElement>('button')
      .map(item => item.element.disabled);

  it('通用及样品草稿可维护两类图片，未保存时禁用；自带印章和已发布的合同没有上传入口', async () => {
    const sample = { sales_order_number: '', production_task_number: '', source_type: 'SAMPLE' as const };
    for (const sheet of [
      makeSheet({ template_code: 'GENERIC', content: { show_image: true } }),
      makeSheet({ content: { show_image: true, order: sample } })
    ]) {
      await render(sheet);
      expect(wrapper.get('[data-testid="sheet-images"]').text()).toMatch(/甲方盖章.*产品图片/s);
      expect(uploads()).toEqual([false, false]);
      await cell('A1').setValue('未保存');
      expect(uploads()).toEqual([true, true]);
      await click(cancel);
      expect(uploads()).toEqual([false, false]);
      wrapper.unmount();
    }
    await render();
    expect(wrapper.text()).toContain('自动带章');
    expect(wrapper.findComponent(ElUpload).exists()).toBe(false);
    wrapper.unmount();
    await render(makeSheet({ template_code: 'GENERIC', status: 'PUBLISHED' }));
    expect(wrapper.findComponent(ElUpload).exists()).toBe(false);
  });

  it('上传盖章用当前版本号，格式不对不上传；移除前要确认', async () => {
    const sealed = makeSheet({
      template_code: 'GENERIC',
      seal_image: { image_file_id: 'seal', original_name: '章.png' }
    });
    await render(makeSheet({ template_code: 'GENERIC' }));
    vi.mocked(api.uploadSupplierPurchaseSheetSealImage).mockResolvedValue({ data: sealed, etag: 'v2' });
    const choose = async (file: File) => {
      wrapper.getComponent(ElUpload).props('onChange')!({ raw: file, name: file.name } as never, []);
      await flushPromises();
    };
    await choose(new File(['x'], '章.pdf', { type: 'application/pdf' }));
    expect(api.uploadSupplierPurchaseSheetSealImage).not.toHaveBeenCalled();
    const seal = new File(['x'], '章.png', { type: 'image/png' });
    await choose(seal);
    expect(api.uploadSupplierPurchaseSheetSealImage).toHaveBeenCalledExactlyOnceWith('sheet-1', seal, 'v1');
    expect(api.fetchSupplierPurchaseSheetPreview).toHaveBeenCalledTimes(2);

    vi.spyOn(ElMessageBox, 'confirm')
      .mockRejectedValueOnce('cancel')
      .mockResolvedValueOnce('confirm' as never);
    vi.mocked(api.deleteSupplierPurchaseSheetSealImage).mockResolvedValue({ data: makeSheet(), etag: 'v3' });
    await button('移除盖章').trigger('click');
    await flushPromises();
    expect(api.deleteSupplierPurchaseSheetSealImage).not.toHaveBeenCalled();
    await button('移除盖章').trigger('click');
    await flushPromises();
    expect(api.deleteSupplierPurchaseSheetSealImage).toHaveBeenCalledExactlyOnceWith('sheet-1', 'v2');
  });
});

describe.each(['FABRIC', 'GENERIC'] as const)('%s 采购表第二至第七条', format => {
  const labels = [
    '二、支付方式和交期',
    '三、产品质量标准',
    '四、送货交接',
    '五、特别说明',
    '六、争议解决',
    '七、合同生效'
  ];
  const contents = [
    format === 'FABRIC' ? '原版交期条款' : '交付前付款',
    '检验合格',
    '到厂交接',
    '分两批交货',
    '双方协商',
    '双方签章生效'
  ];

  /** 原版合同把标题和内容写在同一格，质量标准除外；通用合同分两行 */
  function termsPreview(display: Record<string, string> = {}): PurchaseSheetPreview {
    const texts = labels.flatMap((label, index) => {
      const content = index === 1 ? `1. ${contents[index]}` : contents[index];
      return format === 'GENERIC' || index === 1 ? [label, content] : [`${label}：${content}`];
    });
    return {
      columns: [300],
      width: 300,
      height: texts.length * 25,
      images: [],
      margins: { top: 10, left: 10, right: 10, bottom: 10 },
      terms: {},
      rows: texts.map((text, index) => {
        const address = `A${index + 10}`;
        const value = display[address] ?? text;
        return {
          height: 25,
          cells: [
            {
              address,
              colspan: 1,
              rowspan: 1,
              editable: true,
              editValue: value,
              runs: [{ text: value, style: {} }],
              style: {}
            }
          ]
        };
      })
    };
  }
  const termSheet = (status: Status = 'DRAFT', display: Record<string, string> = {}) =>
    makeSheet({ status, template_code: format, content: { display_cells: display, lines: [] } });
  const renderTerms = (status?: Status, display: Record<string, string> = {}) =>
    render(termSheet(status, display), termsPreview(display));
  const inputs = () => wrapper.findAll<HTMLTextAreaElement>('td textarea');

  it('在合同原格编辑六条，取消还原，保存只提交手填格', async () => {
    await renderTerms();
    const expected: Record<string, string> = {};
    for (const [index, content] of contents.entries()) {
      const input = inputs().find(node => node.element.value.includes(content))!;
      const address = input.element.closest('td')!.dataset.cell!;
      expected[address] = input.element.value.replace(content, `第 ${index + 2} 条补充\n请确认`);
      await input.setValue(expected[address]);
    }
    await click(cancel);
    for (const content of contents) expect(inputs().some(node => node.element.value.includes(content))).toBe(true);
    expect(api.saveSupplierPurchaseSheetDisplay).not.toHaveBeenCalled();

    for (const [address, value] of Object.entries(expected)) await cell(address).setValue(value);
    willSave(termSheet('DRAFT', expected), 'v2', termsPreview(expected));
    await click(save);
    expect(Object.keys(expected)).toHaveLength(6);
    expect(api.saveSupplierPurchaseSheetDisplay).toHaveBeenCalledExactlyOnceWith('sheet-1', expected, 'v1');
    for (const [address, value] of Object.entries(expected)) expect(cell(address).element.value).toBe(value);
  });

  it('重新打开时沿用已保存的手填质量标准，其他条款不受影响', async () => {
    const address = format === 'FABRIC' ? 'A12' : 'A13';
    const standard = ' 检查外观 \n\n 检查尺寸 ';
    await renderTerms('DRAFT', { [address]: standard });
    expect(cell(address).element.value).toBe(standard);
    await cell(address).setValue('临时输入');
    await click(cancel);
    expect(cell(address).element.value).toBe(standard);
    const texts = inputs().map(input => input.element.value);
    for (const content of contents.filter((_, index) => index !== 1)) {
      expect(texts.some(text => text.includes(content))).toBe(true);
    }
    expect(api.saveSupplierPurchaseSheetDisplay).not.toHaveBeenCalled();
  });

  it('已发布合同的条款只读，预览失败后可以重试', async () => {
    vi.mocked(api.fetchSupplierPurchaseSheet).mockResolvedValue({ data: termSheet('PUBLISHED'), etag: 'v1' });
    vi.mocked(api.fetchSupplierPurchaseSheetPreview)
      .mockRejectedValueOnce(new Error('预览暂不可用'))
      .mockResolvedValue(termsPreview());
    await open();
    expect(wrapper.get(`${preview} [role="alert"]`).text()).toContain('采购表预览加载失败，请重试。');
    await click(`${preview} button`);
    for (const content of contents) expect(wrapper.get(preview).text()).toContain(content);
    for (const selector of ['td textarea', save, cancel]) expect(wrapper.find(selector).exists()).toBe(false);
  });
});

interface ContractCase {
  name: string;
  lines: Array<Partial<SupplierPurchaseSheetLine>>;
  rows: string[][];
  recordAmount: string;
  edits: Record<string, string>;
}
const pricing = { anchor_id: 'anchor', quantity: 1400, unit_price: '5' };
const headers = ['产品名称', '产品规格', '物料属性', '颜色', '数量', '含税单价\n（元）', '金额\n（元）'];

// 预览返回 Excel 的数量格式及金额原始精度；页头另显示两位小数的采购记录金额
const contracts: ContractCase[] = [
  {
    name: '按米管材四位单价',
    lines: [{ part_name: '管材', quantity: '3', unit: '米', unit_price: '1.2345', amount: '3.7035' }],
    rows: [['管材', '—', '1 根 × 3 米/根 = 3 米；单价：元/米', '—', '3 米', '1.2345', '3.7035']],
    recordAmount: '3.70',
    edits: { F6: '1.9876', G6: '5.96' }
  },
  {
    name: '管材按米采购保留原根数',
    lines: [{ part_name: '长料', quantity: '2706.8', unit: '米', unit_price: '2.5', amount: '6767' }],
    rows: [['长料', '—', '808 根 × 3.35 米/根 = 2706.8 米；单价：元/米', '—', '2706.8 米', '2.5', '6767']],
    recordAmount: '6767.00',
    edits: { E6: '2700 米', F6: '2.6' }
  },
  {
    name: '管材按重量采购',
    lines: [{ part_name: '钢管', quantity: '300', unit: 'kg', unit_price: '2.5', amount: '750' }],
    rows: [['钢管', '—', '采购重量 300 kg；单价：元/kg', '—', '300 kg', '2.5', '750']],
    recordAmount: '750.00',
    edits: { C6: '包装实重另列', E6: '298 kg', F6: '2.8' }
  },
  {
    name: '五金按重量采购',
    lines: [{ part_name: '铆钉', quantity: '0.04752', unit: 'KG', unit_price: '8.5', amount: '0.4039' }],
    rows: [['铆钉', '—', '—', '—', '0.04752 KG', '8.5', '0.4039']],
    recordAmount: '0.40',
    edits: { E6: '0.05 KG', F6: '9' }
  },
  {
    name: '塑料件规格、材质、要求和颜色分列',
    lines: [{ part_name: '半通', quantity: '48.0000', unit: '只', unit_price: '0.4500', amount: '21.6000' }],
    rows: [['半通', '16', '材质：PE；要求：无毛刺', '黑色', '48 只', '0.45', '21.6']],
    recordAmount: '21.60',
    edits: { C6: '材质：PP；要求：封样比对', D6: '深灰色' }
  },
  {
    name: '套餐主件计价、子件含价且各自保留实物数量',
    lines: [
      { source_purchase_order_line_id: 'anchor', part_name: '扣件', set_pricing: pricing, amount: '7000.0000' },
      { source_purchase_order_line_id: 'strap', part_name: '织带', set_pricing: pricing, amount: '0.0000' }
    ],
    rows: [
      ['扣件', '—', '套餐 1 · 实物 3200 PCS', '—', '1400 套', '5', '7000'],
      ['织带', '—', '套餐 1 · 已含套价', '—', '1600 米', '已含套价', '—']
    ],
    recordAmount: '7000.00',
    edits: { E6: '1500 套', F6: '6', E7: '另附实物清单', F7: '随套提供', G7: '' }
  }
];

describe.each(contracts)('$name', contract => {
  function contractPreview(display: Record<string, string> = {}): PurchaseSheetPreview {
    return {
      columns: [120, 120, 240, 72, 100, 100, 100],
      width: 852,
      height: (contract.rows.length + 1) * 30,
      images: [],
      margins: { left: 8, right: 8, top: 8, bottom: 8 },
      terms: {},
      rows: [headers, ...contract.rows].map((row, index) => ({
        height: 30,
        cells: row.map((printed, column) => {
          const address = `${'ABCDEFG'[column]}${index + 5}`;
          // 服务端把单位留在显示文本中，数字格的编辑值只带数字
          const raw = column === 4 && index > 0 ? printed.split(' ')[0] : printed;
          return {
            address,
            colspan: 1,
            rowspan: 1,
            editable: true,
            editValue: display[address] ?? raw,
            runs: [{ text: display[address] ?? printed, style: {} }],
            style: {}
          };
        })
      }))
    };
  }
  const contractSheet = (status: Status = 'DRAFT') =>
    makeSheet({
      status,
      template_code: 'GENERIC',
      total_amount: contract.lines[0].amount,
      content: { lines: contract.lines.map(line) }
    });

  it.each(['DRAFT', 'PUBLISHED'] as const)('%s 显示原合同的采购单位和金额', async status => {
    await render(contractSheet(status), contractPreview());
    const rows = wrapper.get('table[aria-label="供应商采购表"]').findAll('tbody tr');
    expect(rows.map(row => row.findAll('td').map(item => item.text()))).toEqual([headers, ...contract.rows]);
    expect(wrapper.get('header').text()).toContain(`¥${contract.recordAmount}`);
    expect(wrapper.find('td textarea').exists()).toBe(status === 'DRAFT');
  });

  it('草稿保存只提交手填格，保留来源行、计价依据及采购金额', async () => {
    const sheet = contractSheet();
    await render(sheet, contractPreview());
    const original = structuredClone(sheet.content_snapshot);
    for (const [address, value] of Object.entries(contract.edits)) await cell(address).setValue(value);
    willSave(
      { ...sheet, content_snapshot: { ...original, display_cells: contract.edits } },
      'v2',
      contractPreview(contract.edits)
    );
    await click(save);
    expect(api.saveSupplierPurchaseSheetDisplay).toHaveBeenCalledExactlyOnceWith('sheet-1', contract.edits, 'v1');
    expect(api.saveSupplierPurchaseSheet).not.toHaveBeenCalled();
    expect(sheet.content_snapshot).toEqual(original);
    expect(wrapper.get('header').text()).toContain(`¥${contract.recordAmount}`);
    for (const [address, value] of Object.entries(contract.edits)) expect(cell(address).element.value).toBe(value);
  });
});

it('采购记录金额按分四舍五入，缺少金额时显示待结算', () => {
  expect(money(null)).toBe('待结算');
  expect(money('3.7050')).toBe('¥3.71');
  expect(money(12)).toBe('¥12.00');
  expect(money('99999999999999.9999')).toBe('¥100000000000000.00');
  expect(money('')).toBe('¥—');
});
