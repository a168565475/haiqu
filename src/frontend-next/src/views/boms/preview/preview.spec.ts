import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fetchBomChanges } from '@/api/bomChanges';
import { fetchBomPurchaseResults } from '@/api/bomPurchasing';
import { fetchBom } from '@/api/boms';
import BomPreview from './index.vue';

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { bomId: 'bom-1' } }),
  useRouter: () => ({ push: vi.fn() })
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: () => false }) }));
vi.mock('@/api/boms', () => ({ fetchBom: vi.fn() }));
vi.mock('@/api/bomPurchasing', () => ({ fetchBomPurchaseResults: vi.fn(() => Promise.resolve([])) }));
vi.mock('@/api/bomChanges', () => ({ fetchBomChanges: vi.fn(() => Promise.resolve([])) }));

const capLine = {
  id: 'l1',
  line_number: 4,
  part_name: '脚套',
  material: 'PP',
  plastic_material_number: 'HIDDEN-CODE',
  plastic_color: '黑色',
  specification: '20',
  unit: '个',
  unit_consumption: '2',
  images: []
};
const record = {
  bom_number: 'BOM-TEST',
  order_quantity: '100',
  current_order_quantity: '120',
  version_number: 1,
  sections: [
    { id: 's1', title: '塑料件类', section_type: 'ACCESSORY', lines: [capLine] },
    { id: 's2', title: '面料类', section_type: 'FABRIC', lines: [] }
  ]
};
const pipe = {
  id: 'pipe-1',
  part_name: '上下管',
  length_value: '500',
  unit_consumption: '2',
  tube_cut_piece_count: '5',
  cutting_length_mm: 500,
  pieces_per_product: 2,
  pieces_per_bar: 5,
  raw_values: {},
  images: []
};
const pipes = (lines: object[]) => [{ id: 'pipes', title: '管材类', section_type: 'PROFILE', lines }];
let view: VueWrapper;

async function open(overrides: object = {}) {
  vi.mocked(fetchBom).mockResolvedValue({ ...record, ...overrides } as never);
  view = mount(BomPreview, {
    attachTo: document.body,
    global: { plugins: [ElementPlus], stubs: { BomPrint: true, BomLineImageSummary: true } }
  });
  await flushPromises();
}
const field = (name: string) => view.findAll(`td[data-field="${name}"]`).map(cell => cell.text());
/** 标题下的关键字段：字段名 → 值 */
const facts = () =>
  Object.fromEntries(view.findAll('header dl > div').map(item => [item.get('dt').text(), item.get('dd').text()]));

afterEach(() => {
  view?.unmount();
  vi.clearAllMocks();
});

describe('BOM 预览', () => {
  it('每区按实际字段显示，序号从一开始，不输出原料编号', async () => {
    await open();
    const labels = view.findAll('table')[0].findAll('th');
    expect(labels.map(item => item.text())).toEqual([
      '序号',
      '品名',
      '材质',
      '颜色',
      '规格',
      '单位',
      '单个用量',
      '备注',
      '图片'
    ]);
    expect(field('line_number')).toEqual(['1']);
    expect(view.text()).not.toContain('HIDDEN-CODE');
    expect(view.findAll('nav button').map(item => item.text())).toEqual(['塑料件类1', '面料类0']);
    expect(facts()).toMatchObject({ 'BOM 计算数量': '100', 当前计划数量: '120', 销售订单: '未关联' });
  });

  it('归档档案保留品名规格单位并提示重选', async () => {
    const lines = [{ ...capLine, material_catalog_archived: true }];
    await open({ status: 'VERIFIED', sections: [{ ...record.sections[0], lines }] });
    expect(field('part_name')[0]).toContain('脚套');
    expect(view.get('.archived-catalog').text()).toBe('已停用的旧品名');
    expect(field('specification')).toEqual(['20']);
    expect(field('unit')).toEqual(['个']);
  });

  it('裁剪无米数字段也显示订单套数和片数，不呈现历史耗米', async () => {
    const line = {
      id: 'cut-1',
      part_name: '外袋',
      specification: '20',
      cutting_pieces_per_set: 2,
      cutting_sets_per_product: 3,
      unit: '套',
      images: []
    };
    await open({ sections: [{ id: 'cutting', title: '裁剪明细', section_type: 'FABRIC', lines: [line] }] });
    expect(field('order_cutting_sets')).toEqual(['300']);
    expect(field('order_cutting_pieces')).toEqual(['600']);
    expect(view.text()).not.toMatch(/米\/片|每套耗米|订单耗米/);
  });

  it('旧 BOM 保留 808 根，新版本显示 800 根', async () => {
    const lines = [pipe, { ...pipe, id: 'pipe-2', raw_values: { pipe_plan_version: 3 } }];
    await open({ order_quantity: '2000', sections: pipes(lines) });
    expect(field('branch_count')).toEqual(['808', '800']);
    expect(field('total_consumption')).toEqual(['4000', '4000']);
  });

  it('导入待确认时保留原表采购余量和长料长度', async () => {
    const source = [
      ['730', '2', '8', '5.89'],
      ['910', '4', '6', '5.51'],
      ['265', '6', '22', '5.93']
    ];
    const lines = source.map(([length, consumption, cuts, rawLength], index) => ({
      ...pipe,
      id: `pipe-${index}`,
      length_value: length,
      unit_consumption: consumption,
      tube_cut_piece_count: cuts,
      source_purchase_allowance_percent: '1',
      source_raw_bar_length_m: rawLength,
      cutting_length_mm: Number(length),
      pieces_per_product: Number(consumption),
      pieces_per_bar: Number(cuts),
      raw_values: { pipe_plan_version: 3 }
    }));
    await open({ status: 'PENDING_CONFIRMATION', order_quantity: '500', sections: pipes(lines) });
    expect(field('branch_count')).toEqual(['127', '337', '138']);
    expect(field('tube_cut_length_m')).toEqual(['5.89', '5.51', '5.93']);
    expect(field('suggested_purchase_weight_kg')).toEqual(['—', '—', '—']);
  });

  it.each([
    ['PENDING_CONFIRMATION', '待确认', null, '未关联'],
    ['VERIFIED', '已确认', 'SO-001', 'SO-001']
  ])('状态 %s 显示 %s，销售订单只显示真实关联的单号', async (status, label, order, shown) => {
    await open({ status, order_number: '任务来源编号', source_sales_order_number: order });
    expect(view.get('header').text()).toContain(label);
    expect(facts()['销售订单']).toBe(shown);
    expect(view.text()).not.toContain('任务来源编号');
  });

  it('接口失败显示错误，可重新加载；没有分区时不造表格', async () => {
    vi.mocked(fetchBom).mockRejectedValueOnce(new Error('读取失败'));
    view = mount(BomPreview, { global: { plugins: [ElementPlus], stubs: { BomPrint: true } } });
    await flushPromises();
    expect(view.get('[role="alert"]').text()).toContain('BOM 预览加载失败。');
    vi.mocked(fetchBom).mockResolvedValueOnce({ ...record, sections: [] } as never);
    await view
      .findAll('button')
      .find(item => item.text() === '重新加载')!
      .trigger('click');
    await flushPromises();
    expect(view.text()).not.toContain('加载失败');
    expect(view.text()).toContain('暂无用料分区');
    expect(view.find('table').exists()).toBe(false);
  });

  it('确认后改过的列出修改记录，点开看改前改后；没改过不显示', async () => {
    await open();
    expect(view.text()).not.toContain('修改记录');
    view.unmount();
    vi.mocked(fetchBomChanges).mockResolvedValueOnce([
      {
        id: 'change-1',
        bom_id: 'bom-1',
        product_line_id: 'p1',
        product_name: '折叠椅',
        confirmed_at: '2026-12-27T09:00:00+08:00',
        recorded_at: '2026-12-27T09:00:00+08:00',
        employee_name: '张工',
        reason: '客户改结构',
        changes: [
          {
            kind: 'USAGE',
            component: 'c1',
            bom_line_id: 'l1',
            section: '塑料件类',
            name: '脚套',
            material: '脚套 M6',
            packaging: false,
            before: '每件 2 个',
            after: '每件 4 个'
          }
        ]
      }
    ]);
    await open();
    expect(view.findAll('nav button').map(item => item.text())).toEqual(['塑料件类1', '面料类0', '修改记录1']);
    const records = view.get('[data-testid="bom-change-records"]').text();
    for (const text of ['2026-12-27 09:00', '张工', '客户改结构', '1 处', '改用量', '每件 2 个', '每件 4 个'])
      expect(records).toContain(text);
    expect(records).not.toContain('已下单');
  });

  it('采购实际和 BOM 不一样的列出来，一样的不显示这一块；读不到也不影响看 BOM', async () => {
    vi.mocked(fetchBomPurchaseResults).mockResolvedValueOnce([
      {
        bom_line_id: 'l1',
        section: '塑料件类',
        name: '脚套',
        specification: '20',
        color: '',
        required: '200 个',
        ordered: '250 个',
        result: '多下 50 个'
      }
    ]);
    await open();
    expect(view.findAll('nav button').at(-1)!.text()).toBe('采购情况1');
    const panel = view.get('[data-testid="purchase-results"]').text();
    for (const text of ['BOM 要', '实际', '200 个', '250 个', '多下 50 个', '—']) expect(panel).toContain(text);
    expect(panel).not.toMatch(/供应商|单价/);
    view.unmount();
    vi.mocked(fetchBomPurchaseResults).mockRejectedValueOnce(new Error('失败'));
    await open();
    expect(view.text()).not.toContain('采购情况');
    expect(view.text()).toContain('脚套');
  });

  it('滚到底部时目录选中最后一个分区', async () => {
    await open();
    const scroller = view.get('[aria-label="BOM 只读明细"]');
    Object.defineProperties(scroller.element, {
      clientHeight: { value: 400 },
      scrollHeight: { value: 600 },
      scrollTop: { value: 200 }
    });
    await scroller.trigger('scroll');
    expect(view.get('nav button[aria-current="location"]').text()).toBe('面料类0');
  });
});
