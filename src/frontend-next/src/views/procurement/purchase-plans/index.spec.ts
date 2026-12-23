import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchPurchasePlanDetail, fetchPurchasePlans } from '@/api/purchasePlans';
import { button, mountListPage } from '@/test/list-page';
import type { PurchasePlanDetail, PurchasePlanRow } from '@/types/purchasePlans';
import PurchasePlans from './index.vue';

vi.mock('@/api/purchasePlans', () => ({ fetchPurchasePlans: vi.fn(), fetchPurchasePlanDetail: vi.fn() }));
const list = vi.mocked(fetchPurchasePlans);
const detail = vi.mocked(fetchPurchasePlanDetail);

const row = (overrides: Partial<PurchasePlanRow> = {}) =>
  ({
    id: 'row-1',
    task_id: 'task-1',
    task_number: 'SC-1',
    product_name: '遮阳篷',
    task_quantity: 100,
    task_quantities: [{ quantity: '100.0000', unit: '套' }],
    products: [],
    unpurchased: { quantity: '40.0000', unit: '米' },
    outstanding: [{ quantity: '20.0000', unit: '米' }],
    bom_number: 'BOM-1',
    name: '方管',
    material: '铝',
    specification: '20×20',
    thickness: '1.5',
    cutting_length: '1200',
    raw_length: '6.000',
    hardness: 'T5',
    coating: 'PA 涂层',
    fabric_width: '1.5 米',
    fabric_color: '灰',
    required: { quantity: '100.0000', unit: '米' },
    ordered: [{ quantity: '60.0000', unit: '米' }],
    received: [{ quantity: '40.0000', unit: '米' }],
    progress: '部分到货',
    note: '',
    reminder: {
      status: 'OVERDUE',
      label: '逾期 2 天',
      due: '2026-11-03',
      quantity: '20.0000',
      unit: '米',
      action: '',
      owner: '',
      reference: '',
      reason: '',
      shared: false
    },
    ...overrides
  }) as PurchasePlanRow;
const planDetail = (overrides: Partial<PurchasePlanDetail> = {}): PurchasePlanDetail => ({
  ...row(),
  batches: [],
  source_versions: [],
  purchase_reminders: [],
  ...overrides
});

let wrapper: VueWrapper;
async function open(url = '/list') {
  const mounted = await mountListPage(PurchasePlans, url, []);
  wrapper = mounted.wrapper;
  return mounted.router;
}
const lastQuery = () => list.mock.lastCall![0];
const text = () => wrapper.get('.el-table__body').text();
async function expand(index = 0) {
  await wrapper.findAll('.el-table__expand-icon')[index].trigger('click');
  await flushPromises();
}
async function selectFabric() {
  await wrapper.get('input[value="FABRIC"]').setValue(true);
  await flushPromises();
}

beforeEach(() => {
  vi.clearAllMocks();
  list.mockResolvedValue({ data: [row()], total: 120 });
  detail.mockResolvedValue(planDetail());
});
afterEach(() => wrapper.unmount());

describe('采购计划表', () => {
  it('默认读取管材，显示数量、交期状态、截止日和欠量', async () => {
    await open();
    expect(lastQuery()).toEqual({
      category: 'TUBE',
      task_number: '',
      q: '',
      follow_up: 'ALL',
      owner: '',
      page: 1,
      page_size: 50
    });
    for (const value of ['SC-1', '100 套', '100 米', '60 米', '40 米', '20 米', 'T5', '部分到货']) {
      expect(text()).toContain(value);
    }
    expect(text()).toContain('逾期 2 天');
    expect(text()).toContain('截止 2026-11-03');
    expect(text()).toContain('欠 20 米');
  });

  it('与其他任务共用的批次不显示单独的截止日和欠量', async () => {
    list.mockResolvedValue({ data: [row({ reminder: { ...row().reminder!, shared: true } })], total: 1 });
    await open();
    expect(text()).toContain('逾期 2 天');
    expect(text()).not.toContain('截止');
    expect(text()).not.toContain('欠 ');
  });

  it('按地址栏的材料和任务单号打开', async () => {
    await open('/list?category=FABRIC&task_number=SC-9');
    expect(lastQuery()).toMatchObject({ category: 'FABRIC', task_number: 'SC-9' });
    expect(wrapper.get('thead').text()).toContain('门幅');
    expect(wrapper.get('thead').text()).not.toContain('硬度');
  });

  it('切换材料沿用已查询的条件并回到第一页，不带上未查询的输入', async () => {
    await open('/list?q=方管&page=2');
    expect(lastQuery().page).toBe(2);
    await wrapper.get('input[aria-label="材料名称或规格"]').setValue('未查询');
    await selectFabric();
    expect(lastQuery()).toMatchObject({ category: 'FABRIC', q: '方管', page: 1 });
    expect((wrapper.get('input[aria-label="材料名称或规格"]').element as HTMLInputElement).value).toBe('未查询');
  });

  it('查询去掉首尾空格，重置只清条件不离开当前材料', async () => {
    await open('/list?category=FABRIC');
    await wrapper.get('input[aria-label="生产任务单号"]').setValue(' SC-2 ');
    await wrapper.get('input[aria-label="责任方"]').setValue(' 张三 ');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ category: 'FABRIC', task_number: 'SC-2', owner: '张三', page: 1 });
    await button(wrapper, '重置').trigger('click');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ category: 'FABRIC', task_number: '', owner: '', follow_up: 'ALL' });
  });

  it('选择交期状态立即查询', async () => {
    await open();
    wrapper.findComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'NEAR_DUE');
    wrapper.findComponent({ name: 'ElSelect' }).vm.$emit('change', 'NEAR_DUE');
    await flushPromises();
    expect(lastQuery().follow_up).toBe('NEAR_DUE');
  });

  it('连续查询时取消前一次请求，只显示最后一次结果', async () => {
    let resolve!: (value: { data: PurchasePlanRow[]; total: number }) => void;
    list.mockReturnValueOnce(
      new Promise(done => {
        resolve = done;
      })
    );
    await open();
    await selectFabric();
    expect(list.mock.calls[0][1]!.aborted).toBe(true);
    resolve({ data: [row({ task_number: '迟到的旧任务' })], total: 1 });
    await flushPromises();
    expect(text()).toContain('SC-1');
    expect(text()).not.toContain('迟到的旧任务');
  });

  it('读取失败显示原因并可重试', async () => {
    list.mockRejectedValueOnce(new Error('offline'));
    await open();
    expect(wrapper.text()).toContain('读取采购计划表失败，请稍后重试。');
    await button(wrapper, '重新加载').trigger('click');
    await flushPromises();
    expect(text()).toContain('SC-1');
  });

  it('没有数据时说明', async () => {
    list.mockResolvedValue({ data: [], total: 0 });
    await open();
    expect(wrapper.text()).toContain('暂无符合条件的采购需求');
  });
});

describe('采购批次明细', () => {
  it('展开时才读取，多个来源 BOM 逐个列出需购数量', async () => {
    detail.mockResolvedValue(
      planDetail({
        note: '含损耗',
        source_versions: [
          { bom_number: 'BOM-1', color: '灰', required: { quantity: '60.0000', unit: '米' } },
          { bom_number: 'BOM-2', required: null }
        ]
      })
    );
    await open();
    expect(detail).not.toHaveBeenCalled();
    await expand();
    expect(detail).toHaveBeenCalledWith('row-1', 'task-1', 'TUBE', expect.any(AbortSignal));
    expect(text()).toContain('BOM-1 · 灰');
    expect(text()).toContain('需购 60 米');
    expect(text()).toContain('BOM-2');
    expect(text()).toContain('含损耗');
    expect(text()).toContain('暂无采购批次');
  });

  it('一次只展开一行，迟到的前一行结果不覆盖当前行', async () => {
    list.mockResolvedValue({ data: [row(), row({ id: 'row-2', task_id: 'task-2', task_number: 'SC-2' })], total: 2 });
    let resolve!: (value: PurchasePlanDetail) => void;
    detail
      .mockReturnValueOnce(
        new Promise(done => {
          resolve = done;
        })
      )
      .mockResolvedValueOnce(planDetail({ id: 'row-2', bom_number: 'BOM-第二行' }));
    await open();
    await expand();
    expect(text()).toContain('正在读取采购批次');
    await expand(1);
    resolve(planDetail({ bom_number: 'BOM-第一行' }));
    await flushPromises();
    expect(text()).toContain('BOM-第二行');
    expect(text()).not.toContain('BOM-第一行');
    expect(wrapper.findAll('.el-table__expanded-cell')).toHaveLength(1);
  });

  it('读取失败可重试，重新查询会收起', async () => {
    detail.mockRejectedValueOnce(new Error('offline'));
    await open();
    await expand();
    expect(text()).toContain('读取采购批次失败，请稍后重试。');
    await button(wrapper, '重试').trigger('click');
    await flushPromises();
    expect(text()).toContain('BOM-1');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(wrapper.findAll('.el-table__expanded-cell')).toHaveLength(0);
  });
});
