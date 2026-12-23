import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia } from 'pinia';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchMaterialTracking, fetchMaterialTrackingDetail } from '@/api/materialTracking';
import ProtectedAttachmentLink from '@/components/common/ProtectedAttachmentLink.vue';
import type { MaterialTrackingDetail, MaterialTrackingList, MaterialTrackingRow } from '@/types/materialTracking';
import { cellText, groups, hasDetail } from './tracking-stages';
import MaterialTracking from './index.vue';

vi.mock('@/api/materialTracking', () => ({
  fetchMaterialTracking: vi.fn(),
  fetchMaterialTrackingDetail: vi.fn(),
  materialTrackingBomFileUrl: (productId: string, bomId: string) => `/files/${productId}/${bomId}/`
}));
const fetchList = vi.mocked(fetchMaterialTracking);
const fetchDetail = vi.mocked(fetchMaterialTrackingDetail);

const empty = { date: null, batch_count: 0, note: '' };
const product = { name: '示例折叠椅', specification: '标准款', material: '钢管', unit: '把' };
const red = { ...product, color: '红色', quantity: '30' };
const blue = { ...product, color: '蓝色', quantity: '20' };
const task: MaterialTrackingRow = {
  id: 'product-1',
  task_number: 'TEST-001',
  product_name: product.name,
  order_quantity: '50',
  order_unit: '把',
  color: '',
  products: [red, blue],
  coating_factories: [],
  assembly_lines: [],
  finished_quantities: [],
  bom: null,
  has_packaging_requirements: false,
  stages: {
    steel_purchase: empty,
    metal_issue: empty,
    metal_completion: { date: '2026-01-12', batch_count: 1, note: '' },
    metal_report: { date: '2026-01-15', batch_count: 1, note: '' },
    coating_dispatch: empty,
    coating_receipt: empty,
    fabric_purchase: empty,
    fabric_arrival: empty,
    sewn_receipt: empty,
    plastic_purchase: empty,
    plastic_receipt: empty,
    hardware_purchase: empty,
    hardware_receipt: empty,
    packaging_purchase: empty,
    packaging_receipt: empty,
    assembly_first: empty,
    assembly_completion: empty,
    finished_receipt: empty
  }
};
const listOf = (...data: MaterialTrackingRow[]): MaterialTrackingList => ({
  data,
  meta: { total: data.length, page: 1, page_size: 50, total_pages: 1 }
});
const detailOf = (overrides: Partial<MaterialTrackingDetail> = {}): MaterialTrackingDetail => ({
  batches: [],
  fabrics: [],
  packaging_requirements: '',
  ...overrides
});
const batch = { party: '', material: '金工', unit: '把', note: '' };

let wrapper: VueWrapper;
async function open(url = '/list') {
  const blank = { render: () => null };
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/list', component: blank },
      { path: '/boms/:bomId', name: 'bom-preview', component: blank }
    ]
  });
  await router.push(url);
  wrapper = mount(MaterialTracking, {
    attachTo: document.body,
    global: {
      plugins: [router, ElementPlus, createPinia()],
      stubs: {
        AppWindowDialog: {
          props: ['modelValue', 'title'],
          template: '<section v-if="modelValue" role="dialog"><h2>{{ title }}</h2><slot /></section>'
        }
      }
    }
  });
  await flushPromises();
}
const row = () => wrapper.get('.el-table__row');
const dialog = () => wrapper.get('[role="dialog"]');

beforeEach(() => {
  vi.clearAllMocks();
  fetchList.mockResolvedValue(listOf(task));
  fetchDetail.mockResolvedValue(detailOf());
});
afterEach(() => wrapper?.unmount());

describe('材料跟踪的金工记录', () => {
  it('同一任务并列展示合格完成日和报工日，点开各列只列出对应日期、原单和款色', async () => {
    fetchDetail.mockResolvedValue(
      detailOf({
        batches: [
          {
            ...batch,
            kind: 'metal_report',
            date: '2026-01-15',
            number: 'REPORT-02',
            products: [blue],
            quantity: '20'
          },
          {
            ...batch,
            kind: 'metal_completion',
            date: '2026-01-12',
            number: 'DONE-01',
            products: [red],
            quantity: '30'
          }
        ]
      })
    );
    await open();
    expect(row().text()).toContain('TEST-001');
    expect(row().text()).toContain('50 把');
    expect(row().get('.product-list-summary__count').text()).toBe('+1');
    expect(
      row()
        .findAll('.tracking-cell-link')
        .map(item => item.text())
    ).toEqual(['2026-01-12', '2026-01-15']);

    async function check([label, date, number, color]: string[]) {
      await row().get(`[aria-label="${label} ${date}"]`).trigger('click');
      await flushPromises();
      expect(fetchDetail).toHaveBeenLastCalledWith(task.id, expect.any(AbortSignal));
      expect(dialog().get('h2').text()).toBe(`TEST-001 · 示例折叠椅 · ${label}`);
      expect(dialog().findAll('.el-table__row')).toHaveLength(1);
      const cells = dialog()
        .get('.el-table__row')
        .findAll('td')
        .map(cell => cell.text());
      expect(cells.slice(0, 3)).toEqual([date, number, color]);
    }
    await check(['最近金工合格完成日', '2026-01-12', 'DONE-01', '红色']);
    await check(['最近金工报工日', '2026-01-15', 'REPORT-02', '蓝色']);
  });
});

describe('材料跟踪列表', () => {
  it('十九个环节都在列表里，没有遗漏或重复', () => {
    const stages = groups.flatMap(group => group.lines.map(line => line.stage));
    expect(new Set(stages).size).toBe(stages.length);
    expect([...stages].sort()).toEqual([...Object.keys(task.stages), 'coating_factories'].sort());
  });

  it('装配、成品、喷塑厂家和布料说明按原规则显示', () => {
    const value: MaterialTrackingRow = {
      ...task,
      coating_factories: ['甲厂', '乙厂'],
      assembly_lines: [1, 3],
      finished_quantities: [
        { quantity: '10', unit: '把' },
        { quantity: '2', unit: '套' }
      ],
      stages: {
        ...task.stages,
        assembly_first: { date: '2026-02-01', batch_count: 2, note: '' },
        assembly_completion: { date: null, batch_count: 1, note: '' },
        fabric_arrival: { date: null, batch_count: 0, note: '部分到货' }
      }
    };
    expect(cellText(value, 'assembly_first')).toBe('2026-02-01 / 1、3 号线');
    expect(cellText(value, 'assembly_completion')).toBe('部分工序已完工');
    expect(cellText(value, 'finished_receipt')).toBe('10 把 / 2 套');
    expect(cellText(task, 'finished_receipt')).toBe('0');
    expect(cellText(value, 'coating_factories')).toBe('甲厂、乙厂');
    expect(cellText(value, 'fabric_arrival')).toBe('部分到货');
    expect(hasDetail(value, 'fabric_arrival')).toBe(true);
    expect(hasDetail(value, 'coating_factories')).toBe(true);
    expect(hasDetail(task, 'fabric_arrival')).toBe(false);
  });

  it('按地址栏的任务单号查询，查询时去掉首尾空格并回到第一页', async () => {
    fetchList.mockResolvedValue({ data: [task], meta: { total: 120, page: 2, page_size: 50, total_pages: 3 } });
    await open('/list?task_number=TEST-001&page=2');
    expect(fetchList).toHaveBeenLastCalledWith(
      { task_number: 'TEST-001', page: 2, page_size: 50 },
      expect.any(AbortSignal)
    );
    await wrapper.get('input[aria-label="生产任务单号"]').setValue(' TEST-002 ');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(fetchList).toHaveBeenLastCalledWith(
      { task_number: 'TEST-002', page: 1, page_size: 50 },
      expect.any(AbortSignal)
    );
    expect(fetchList.mock.calls[0][1].aborted).toBe(true);
  });

  it('没有结果时按是否筛选说明', async () => {
    fetchList.mockResolvedValue(listOf());
    await open('/list?task_number=NONE');
    expect(wrapper.text()).toContain('未找到该生产任务单的可见产品');
  });

  it('连续点开两格只显示最后一格的明细', async () => {
    let finish!: (value: MaterialTrackingDetail) => void;
    fetchDetail.mockReturnValueOnce(
      new Promise(resolve => {
        finish = resolve;
      })
    );
    await open();
    const [completion, report] = row().findAll('.tracking-cell-link');
    await completion.trigger('click');
    await report.trigger('click');
    await flushPromises();
    expect(fetchDetail.mock.calls[0][1].aborted).toBe(true);
    finish(
      detailOf({
        batches: [{ ...batch, kind: 'metal_report', date: '2026-01-01', number: '迟到的明细', quantity: '1' }]
      })
    );
    await flushPromises();
    expect(dialog().text()).not.toContain('迟到的明细');
  });
});

describe('BOM 和包装要求', () => {
  it('有源文件时下载，没有时打开预览，包装要求原样显示', async () => {
    fetchList.mockResolvedValue(
      listOf(
        { ...task, bom: { id: 'bom-1', file_name: 'a.xlsx' }, has_packaging_requirements: true },
        { ...task, id: 'product-2', bom: { id: 'bom-2', file_name: '' } }
      )
    );
    fetchDetail.mockResolvedValue(detailOf({ packaging_requirements: '每箱 4 把' }));
    await open();
    expect(wrapper.getComponent(ProtectedAttachmentLink).props()).toMatchObject({
      src: '/files/product-1/bom-1/',
      filename: 'a.xlsx',
      download: true
    });
    expect(wrapper.get('a[href="/boms/bom-2"]').text()).toBe('BOM 预览');
    await wrapper
      .findAll('button')
      .find(item => item.text() === '包装要求')!
      .trigger('click');
    await flushPromises();
    expect(dialog().text()).toContain('每箱 4 把');
    expect(dialog().get('h2').text()).toContain('包装要求');
  });
});
