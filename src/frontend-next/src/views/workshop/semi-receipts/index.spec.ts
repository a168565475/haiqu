import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import ElementPlus, { ElMessage, ElMessageBox } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/internalReceipts';
import type { SemiReceiptRecord } from '@/types/internalReceipt';
import SemiReceipts from './index.vue';

vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ user: {}, hasPermission: () => false }) }));
vi.mock('@/api/internalReceipts', () => ({
  fetchSemiReceiptRecords: vi.fn(),
  fetchSemiReceiptRecord: vi.fn(),
  deleteInternalReceiptRecord: vi.fn()
}));

const record: SemiReceiptRecord = {
  id: 'record-1',
  receipt_number: 'RK-001',
  source: 'INTERNAL',
  source_display: '厂内车缝',
  production_order: 'HT-001',
  product: '折叠椅',
  stage: '车缝完成',
  quantity: '20',
  unit: '套',
  receipt_date: '2026-10-20',
  status: 'CONFIRMED',
  warehouse: '半成品仓',
  zone: '一楼',
  actor: '仓管员',
  remark: '',
  attributes: {
    part_name: '椅套',
    category: '裁片',
    material: '涤纶',
    specification: '600D',
    color: '黑色',
    unit_name: '套'
  },
  source_detail: {
    required: '100',
    received_before: '10',
    received_after: '30',
    input_quantity: null,
    input_unit: '米'
  }
};

let wrapper: VueWrapper;
let router: Router;
async function open(url = '/list') {
  router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/list', component: { render: () => null } }]
  });
  await router.push(url);
  wrapper = mount(SemiReceipts, {
    attachTo: document.body,
    global: {
      plugins: [router, ElementPlus],
      stubs: {
        AppWindowDialog: {
          props: ['modelValue', 'title'],
          template:
            '<section v-if="modelValue" role="dialog"><h1>{{ title }}</h1><slot/><slot name="footer"/></section>'
        }
      }
    }
  });
  await flushPromises();
}
const lastQuery = () => vi.mocked(api.fetchSemiReceiptRecords).mock.lastCall![0];
const listOf = (items: SemiReceiptRecord[], total = items.length) =>
  vi.mocked(api.fetchSemiReceiptRecords).mockResolvedValue({ items, total });
const listRows = () => wrapper.findAll('.el-table__row');
const dialog = () => wrapper.get('[role="dialog"]');
async function view(detail: SemiReceiptRecord) {
  vi.mocked(api.fetchSemiReceiptRecord).mockResolvedValue(detail);
  await wrapper.get('[data-testid="view-semi-receipt"]').trigger('click');
  await flushPromises();
}

beforeEach(() => {
  vi.resetAllMocks();
  listOf([record]);
});
afterEach(() => wrapper.unmount());

describe('车间半成品入库记录', () => {
  it('以厂内入库记录为来源，只显示查看操作', async () => {
    listOf([{ ...record, status: 'PENDING', can_delete: true }]);
    await open();
    expect(wrapper.get('h1').text()).toBe('半成品入库记录');
    expect(listRows()[0].text()).toContain('待入库');
    expect(
      listRows()[0]
        .findAll('button')
        .map(item => item.text())
    ).toEqual(['查看']);
    expect(wrapper.text()).not.toContain('直接入库');
    expect(wrapper.text()).not.toContain('确认入库');
    expect(wrapper.text()).not.toContain('删除');
    expect(lastQuery()).toMatchObject({ direction: 'IN', source: 'INTERNAL', page: 1, search: '' });
  });

  it('显示原提交人，没有记录的显示为空', async () => {
    listOf([
      { ...record, submitted_by: '车间提交人' },
      { ...record, id: 'legacy' }
    ]);
    await open();
    expect(wrapper.findAll('[data-testid="submitter"]').map(item => item.text())).toEqual(['车间提交人', '—']);
    const [first] = listRows();
    for (const text of [
      'HT-001',
      'RK-001',
      '折叠椅',
      '黑色',
      '涤纶',
      '600D',
      '裁片',
      '厂内车缝',
      '车缝完成',
      '20 套'
    ]) {
      expect(first.text()).toContain(text);
    }
  });

  it('在表格底部翻页，切换每页条数回到首页', async () => {
    listOf([record], 120);
    await open();
    expect(wrapper.text()).toContain('共 120 条');
    const pagination = wrapper.getComponent({ name: 'ElPagination' });
    expect(pagination.props('pageSizes')).toEqual([20, 50, 100]);
    pagination.vm.$emit('update:current-page', 2);
    await flushPromises();
    expect(lastQuery()).toMatchObject({ page: 2, page_size: 50, source: 'INTERNAL' });
    pagination.vm.$emit('update:page-size', 20);
    await flushPromises();
    expect(lastQuery()).toMatchObject({ page: 1, page_size: 20 });
  });

  it('翻到的页已经没有记录时回到第一页', async () => {
    let finish!: (value: { items: SemiReceiptRecord[]; total: number }) => void;
    vi.mocked(api.fetchSemiReceiptRecords)
      .mockResolvedValueOnce({ items: [record], total: 160 })
      .mockReturnValueOnce(
        new Promise(resolve => {
          finish = resolve;
        })
      )
      .mockResolvedValueOnce({ items: [record], total: 120 });
    await open();
    wrapper.getComponent({ name: 'ElPagination' }).vm.$emit('update:current-page', 4);
    // 地址栏先写上第 4 页，之后接口才返回，与真实顺序一致
    await flushPromises();
    finish({ items: [], total: 120 });
    await flushPromises();
    expect(vi.mocked(api.fetchSemiReceiptRecords).mock.calls.map(([query]) => query.page)).toEqual([1, 4, 1]);
    expect(listRows()[0].text()).toContain('RK-001');
  });

  it('按地址栏的日期和产品线查询，换产品线时按新打开处理', async () => {
    await open('/list?product_line_id=line-1&search=椅套&dates=2026-10-01,2026-10-31');
    expect(lastQuery()).toMatchObject({
      product_line_id: 'line-1',
      search: '椅套',
      date_from: '2026-10-01',
      date_to: '2026-10-31'
    });
    await view(record);
    await router.push('/list?product_line_id=line-2');
    await flushPromises();
    expect(lastQuery()).toMatchObject({ product_line_id: 'line-2', search: '', date_from: undefined, page: 1 });
    expect(router.currentRoute.value.query).toEqual({ product_line_id: 'line-2' });
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
  });

  it('读取失败显示后端原因', async () => {
    const failure = new AxiosError('failed');
    failure.response = { status: 400, data: { error: { message: '日期范围不正确。' } } } as never;
    vi.mocked(api.fetchSemiReceiptRecords).mockRejectedValue(failure);
    await open();
    expect(wrapper.get('[role="alert"]').text()).toContain('日期范围不正确。');
  });
});

describe('来源详情', () => {
  it('多部位单按单位汇总，并逐行展示各部位而非只展示首行', async () => {
    const pending: SemiReceiptRecord = {
      ...record,
      status: 'PENDING',
      warehouse: '',
      zone: '',
      quantity: '',
      unit: '',
      quantity_totals: [
        { quantity: '2', unit: '个' },
        { quantity: '3', unit: '件' }
      ],
      lines: ['床面', '外袋'].map((name, index) => ({
        id: name,
        quantity: String(index + 2),
        unit: index ? '件' : '个',
        stage: '车缝完成',
        attributes: { ...record.attributes, part_name: name }
      }))
    };
    listOf([pending]);
    await open();
    expect(listRows()[0].text()).toContain('2 个、3 件');
    await view(pending);
    expect(api.fetchSemiReceiptRecord).toHaveBeenCalledWith('record-1', 'IN');
    expect(dialog().text()).toContain('床面');
    expect(dialog().text()).toContain('外袋');
    expect(dialog().text()).toContain('待仓库分配');
    expect(dialog().text()).not.toContain('确认入库');
    expect(dialog().text()).not.toContain('部位入库进度');
  });

  it('按单据的实际属性分列，数量取每条明细', async () => {
    await open();
    await view({
      ...record,
      lines: [
        {
          id: 'metal',
          unit: '支',
          quantity: '40000',
          stage: '金工完成',
          attributes: {
            part_name: '上下管',
            category: '管材类',
            material: '铁',
            color: '',
            unit_name: '支',
            tube_shape: '圆管',
            tube_diameter: '17',
            tube_thickness: '1.5',
            cutting_length_mm: 530
          },
          progress: {
            required: '50000',
            received_before: '3000',
            received_after: '43000',
            input_quantity: '40000',
            input_unit: '支'
          }
        },
        {
          id: 'cut',
          unit: '片',
          quantity: '20000',
          stage: '裁剪完成',
          attributes: {
            ...record.attributes,
            part_name: '左扶手裁片',
            specification: '52*52*92',
            component_attributes: { specification: '60*60*107' }
          }
        }
      ]
    });
    expect(dialog().text()).toContain('半成品仓 / 一楼');
    const table = wrapper.get('[data-testid="receipt-lines"]');
    const headers = table.findAll('th').map(cell => cell.text());
    const lines = table.findAll('.el-table__row').map(item => item.findAll('td').map(cell => cell.text()));
    expect(headers).toEqual(expect.arrayContaining(['截面形状', '截面尺寸', '厚度', '下料长度', '部位规格', '数量']));
    expect(lines[0][headers.indexOf('截面尺寸')]).toBe('17');
    expect(lines[0][headers.indexOf('下料长度')]).toBe('530 mm');
    expect(lines[0][headers.indexOf('数量')]).toBe('40,000 支');
    expect(lines[1][headers.indexOf('下料长度')]).toBe('—');
    expect(lines[1][headers.indexOf('部位规格')]).toBe('60*60*107');
    expect(headers).not.toContain('硬度');
    expect(dialog().text()).not.toContain('本次对应原料投入');
  });

  it('已入库的两色打开同批明细，原单和库区分行', async () => {
    const parts = ['藏青', '深灰'].map((color, index) => ({
      ...record,
      id: `doc-${index}`,
      receipt_number: `RK-${index}`,
      product_color: color,
      quantity: '10',
      zone: index ? '二楼' : '一楼'
    }));
    const batch: SemiReceiptRecord = {
      ...parts[0],
      plan_category: 'SEWING',
      quantity: '20',
      batch_items: parts,
      lines: parts
    };
    listOf([batch]);
    await open();
    expect(listRows()).toHaveLength(1);
    expect(listRows()[0].get('.product-list-summary__count').text()).toBe('+1');
    await view(batch);
    expect(dialog().text()).toContain('2 款色 · 20 套');
    const docs = wrapper.get('[data-testid="receipt-batches"]').findAll('.el-table__row');
    expect(docs).toHaveLength(2);
    for (const text of ['RK-0', '藏青', '一楼']) expect(docs[0].text()).toContain(text);
    for (const text of ['RK-1', '深灰', '二楼']) expect(docs[1].text()).toContain(text);
    expect(dialog().text()).not.toContain('确认入库');
  });

  it('连续打开两张单只显示最后一张', async () => {
    let finish!: (value: SemiReceiptRecord) => void;
    vi.mocked(api.fetchSemiReceiptRecord)
      .mockReturnValueOnce(
        new Promise(resolve => {
          finish = resolve;
        })
      )
      .mockResolvedValueOnce({ ...record, production_order: 'HT-002' });
    listOf([record, { ...record, id: 'record-2' }]);
    await open();
    const [first, second] = wrapper.findAll('[data-testid="view-semi-receipt"]');
    await first.trigger('click');
    await second.trigger('click');
    await flushPromises();
    finish({ ...record, production_order: 'HT-迟到' });
    await flushPromises();
    expect(dialog().get('h2').text()).toBe('HT-002');
  });
});

describe('删掉填错的半成品入库', () => {
  const pending: SemiReceiptRecord = {
    ...record,
    status: 'PENDING',
    can_delete: true,
    etag: '"v2"',
    receipt_id: 'main-1'
  };

  it('自己交的、仓库还没收的可以删，取消就不动', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    listOf([pending]);
    await open();
    await view(pending);
    const press = async () => {
      await wrapper.get('[data-testid="remove-receipt"]').trigger('click');
      await flushPromises();
    };
    await press();
    expect(api.deleteInternalReceiptRecord).not.toHaveBeenCalled();
    confirm.mockResolvedValueOnce('confirm' as never);
    await press();
    expect(api.deleteInternalReceiptRecord).toHaveBeenCalledExactlyOnceWith('main-1', '"v2"');
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
  });

  it('仓库刚好收了，说明原因并重新读列表', async () => {
    vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
    const failed = vi.spyOn(ElMessage, 'error').mockReturnValue({ close: vi.fn() } as never);
    vi.mocked(api.deleteInternalReceiptRecord).mockRejectedValue({
      isAxiosError: true,
      response: { status: 409, data: { error: { message: '这张单已经入库。' } } }
    });
    listOf([pending]);
    await open();
    await view(pending);
    await wrapper.get('[data-testid="remove-receipt"]').trigger('click');
    await flushPromises();
    expect(failed).toHaveBeenCalledWith('这张单已经入库。');
    expect(api.fetchSemiReceiptRecords).toHaveBeenCalledTimes(2);
  });

  it('已经入库的、别人交的没有删除按钮', async () => {
    await open();
    await view(record);
    expect(wrapper.find('[data-testid="remove-receipt"]').exists()).toBe(false);
    await view({ ...pending, can_delete: false });
    expect(wrapper.find('[data-testid="remove-receipt"]').exists()).toBe(false);
  });
});
