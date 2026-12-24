import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import ElementPlus, { ElDropdown, ElMessageBox, ElOption, ElPagination, ElSelect } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/internalReceipts';
import type { SemiReceiptRecord } from '@/types/internalReceipt';
import SemiRecords from './index.vue';

const auth = vi.hoisted(() => ({ permissions: new Set<string>() }));
vi.mock('@/api/internalReceipts', () => ({
  fetchSemiReceiptRecords: vi.fn(),
  fetchSemiReceiptRecord: vi.fn(),
  confirmInternalReceiptRecord: vi.fn(),
  confirmInternalReceiptBatch: vi.fn(),
  deleteInternalReceiptRecord: vi.fn()
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { is_superuser: false },
    hasPermission: (permission: string) => auth.permissions.has(permission)
  })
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
const page = { render: () => null };

async function open(name = 'semi-receipt-records', query: Record<string, string> = {}) {
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/in', name: 'semi-receipt-records', component: page },
      { path: '/out', name: 'semi-outbound-records', component: page },
      { path: '/materials', name: 'material-inventory', component: page }
    ]
  });
  await router.push({ name, query });
  wrapper = mount(SemiRecords, {
    attachTo: document.body,
    global: {
      plugins: [router, ElementPlus],
      stubs: {
        DirectSemiReceiptPicker: true,
        OutboundDocumentLines: true,
        ReceiptBatchColors: true,
        OutboundSummary: true,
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

const list = vi.mocked(api.fetchSemiReceiptRecords);
const listOf = (items: SemiReceiptRecord[], total = items.length) => list.mockResolvedValue({ items, total });
const listRows = () => wrapper.findAll('.el-table__row');
const headers = (scope: { findAll: VueWrapper['findAll'] } = wrapper) =>
  scope.findAll('thead th').map(cell => cell.text());
const dialog = () => wrapper.get('[role="dialog"]');
const action = (key: string) => wrapper.findAll(`[data-action="${key}"]`);
const confirmButton = () => wrapper.get('[data-testid="confirm-receipt-in-detail"]');
const select = (label: string) => wrapper.findAllComponents(ElSelect).find(item => item.props('ariaLabel') === label)!;
const directButton = () => wrapper.findAll('button').find(item => item.text() === '直接入库');

/** 三个操作时，删除收在“更多”菜单里 */
async function removeRow() {
  const direct = action('delete');
  if (direct.length) await direct[0]!.trigger('click');
  else wrapper.getComponent(ElDropdown).vm.$emit('command', 'delete');
  await flushPromises();
}
async function openDetail(detail: SemiReceiptRecord, key = 'view') {
  vi.mocked(api.fetchSemiReceiptRecord).mockResolvedValue(detail);
  await action(key)[0]!.trigger('click');
  await flushPromises();
}
async function choose(label: string, value: string) {
  select(label).vm.$emit('update:modelValue', value);
  select(label).vm.$emit('change', value);
  await flushPromises();
}
/** 事实清单里“标签 → 内容” */
const factsOf = (testId: string) =>
  Object.fromEntries(
    wrapper
      .get(`[data-testid="${testId}"]`)
      .findAll('dl > div')
      .map(item => [item.get('dt').text(), item.get('dd').text()])
  );

beforeEach(() => {
  vi.resetAllMocks();
  auth.permissions = new Set(['inventory.confirm_internalsemifinishedreceipt']);
  vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue(
    'confirm' as unknown as Awaited<ReturnType<typeof ElMessageBox.confirm>>
  );
  listOf([record]);
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
  vi.restoreAllMocks();
});

describe('车间入库列表', () => {
  it('仅授予直接入库的仓管看见入口，出库记录不显示', async () => {
    auth.permissions.add('inventory.view_internalsemifinishedreceipt');
    await open();
    expect(directButton()).toBeUndefined();
    wrapper.unmount();
    auth.permissions.add('inventory.direct_internalsemifinishedreceipt');
    await open();
    await directButton()!.trigger('click');
    expect(wrapper.findComponent({ name: 'DirectSemiReceiptPicker' }).exists()).toBe(true);
    wrapper.unmount();
    await open('semi-outbound-records');
    expect(directButton()).toBeUndefined();
  });

  it('显示原提交人，没有提交人的旧单留空', async () => {
    listOf([
      { ...record, submitted_by: '车间提交人' },
      { ...record, id: 'legacy' }
    ]);
    await open();
    expect(wrapper.get('h1').text()).toBe('车间入库');
    expect(headers()[0]).toBe('任务单号 / 入库单号');
    expect(listRows()[0]!.text()).toContain('HT-001');
    expect(headers()).not.toContain('部位');
    expect(headers()).not.toContain('厚度');
    expect(wrapper.findAll('[data-testid="submitter"]').map(cell => cell.text())).toEqual(['车间提交人', '—']);
  });

  it('翻页和每页条数，切换条数回到首页', async () => {
    listOf([record], 120);
    await open();
    const pagination = wrapper.getComponent(ElPagination);
    expect(pagination.props('pageSizes')).toEqual([20, 50, 100]);
    pagination.vm.$emit('update:current-page', 2);
    await flushPromises();
    expect(list).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2, page_size: 50, source: '' }));
    pagination.vm.$emit('update:page-size', 20);
    await flushPromises();
    expect(list).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1, page_size: 20 }));
  });

  it('刷新后当前页已空时回到第一页', async () => {
    let finish!: (value: { items: SemiReceiptRecord[]; total: number }) => void;
    list
      .mockResolvedValueOnce({ items: [record], total: 60 })
      .mockReturnValueOnce(
        new Promise(resolve => {
          finish = resolve;
        })
      )
      .mockResolvedValueOnce({ items: [record], total: 50 });
    await open();
    wrapper.getComponent(ElPagination).vm.$emit('update:current-page', 2);
    // 地址栏先写上第 2 页，之后接口才返回，与真实顺序一致
    await flushPromises();
    finish({ items: [], total: 50 });
    await flushPromises();
    expect(list.mock.calls.map(([query]) => query.page)).toEqual([1, 2, 1]);
    expect(listRows()[0]!.text()).toContain('RK-001');
  });

  it('来源、关键字和日期按原参数查询，带着产品线进来只看那一款', async () => {
    await open('semi-receipt-records', { product_line_id: 'line-1' });
    expect(list).toHaveBeenLastCalledWith({
      direction: 'IN',
      page: 1,
      page_size: 50,
      source: '',
      search: '',
      date_from: undefined,
      date_to: undefined,
      product_line_id: 'line-1'
    });
    await wrapper.get('input[type="search"], .list-search input').setValue(' RK-001 ');
    await choose('入库来源', 'EXTERNAL');
    expect(list).toHaveBeenLastCalledWith(expect.objectContaining({ source: 'EXTERNAL', search: 'RK-001' }));
  });

  it('待确认多部位单按单位汇总，详情逐行展示各部位', async () => {
    const pending: SemiReceiptRecord = {
      ...record,
      status: 'PENDING',
      quantity: '',
      unit: '',
      quantity_totals: [
        { quantity: '2', unit: '个' },
        { quantity: '3', unit: '件' }
      ],
      lines: ['床面', '外袋'].map((part_name, index) => ({
        id: `p${index}`,
        bom_line_id: `b${index}`,
        quantity: String(index + 2),
        unit: index ? '件' : '个',
        stage: '车缝完成',
        attributes: { ...record.attributes, part_name }
      }))
    };
    listOf([pending]);
    await open();
    expect(listRows()[0]!.text()).toContain('2 个、3 件');
    await openDetail(pending);
    expect(dialog().text()).toContain('床面');
    expect(dialog().text()).toContain('外袋');
    expect(dialog().text()).not.toContain('部位入库进度');
  });
});

describe('半成品出库记录', () => {
  it('旧流水逐条列出实物属性，查看时按出库方向读取', async () => {
    await open('semi-outbound-records');
    expect(wrapper.get('h1').text()).toBe('半成品出库记录');
    expect(headers()[0]).toBe('任务单号 / 出库单号');
    expect(headers()).toEqual(expect.arrayContaining(['部位', '厚度']));
    expect(action('confirm')).toHaveLength(0);
    await openDetail({
      ...record,
      source_detail: { ...record.source_detail, before_quantity: '50', after_quantity: '30' }
    });
    expect(api.fetchSemiReceiptRecord).toHaveBeenCalledWith('record-1', 'OUT');
    expect(factsOf('record-facts')).toMatchObject({ 出库单号: 'RK-001', 出库日期: '2026-10-20' });
    expect(dialog().text()).toContain('出库前库存50');
    expect(dialog().text()).toContain('出库后库存30');
  });

  it('整单出库一行按单位显示数量，查看打开分组明细，不提供入库操作', async () => {
    const totals = [
      { quantity: '30000', unit: '支' },
      { quantity: '5000', unit: '个' }
    ];
    const lines = ['PIPE', 'SEWN_PART', 'SEWN_PART'].map((kind, i) => ({
      kind,
      item_name: i ? '椅面' : '交叉管',
      unit: i ? '个' : '支',
      quantity: ['30000', '1800', '3200'][i]!,
      warehouse: '半成品仓',
      zone: '一楼',
      specification: '',
      color: ['银色', '藏青', '深灰'][i]!,
      movements: []
    }));
    const issued: SemiReceiptRecord = {
      ...record,
      receipt_number: 'LL015',
      quantity: '',
      unit: '',
      quantity_totals: totals,
      outbound: {
        number: 'LL015',
        workshop: '装配车间',
        lines,
        products: ['藏青', '深灰'].map(color => ({
          name: '椅子',
          color,
          material: '',
          specification: '',
          voucher: 'LL016',
          totals
        }))
      }
    };
    listOf([issued]);
    await open('semi-outbound-records');
    expect(listRows()[0]!.text()).toContain('30,000 支、5,000 个');
    expect(listRows()[0]!.text()).toContain('装配车间');
    expect(wrapper.getComponent({ name: 'ReceiptBatchColors' }).props('products')).toHaveLength(2);
    await openDetail(issued);
    expect(api.fetchSemiReceiptRecord).toHaveBeenCalledWith('record-1', 'OUT');
    expect(wrapper.getComponent({ name: 'OutboundDocumentLines' }).props('document')).toEqual(issued.outbound);
    expect(dialog().text()).not.toContain('确认入库');
  });
});

describe('入库来源详情', () => {
  it('委外总单入库按本次实收展示支或套，不推算批次少回', async () => {
    await open();
    await openDetail({
      ...record,
      source: 'EXTERNAL',
      source_detail: {
        source_type: 'TUBE_OUTSOURCING_RETURN',
        is_plan: true,
        source_number: 'WF-总单',
        receipt_number: 'RK-批次',
        received_quantity: '200',
        output_unit: '套'
      }
    });
    expect(dialog().text()).toContain('委外总单入库');
    expect(factsOf('record-facts')).toMatchObject({ 委外总单: 'WF-总单' });
    expect(factsOf('return-facts')).toEqual({ 入库单号: 'RK-批次', 本次实收: '200 套' });
  });

  it.each(['SEWING', 'PUBLIC_CUTTING'])('非总单裁片回货 %s 沿保存单位展示数量', async sourceKind => {
    await open();
    await openDetail({
      ...record,
      source: 'EXTERNAL',
      unit: sourceKind === 'SEWING' ? '支' : '套',
      source_detail: {
        source_type: 'TUBE_OUTSOURCING_RETURN',
        is_plan: false,
        source_kind_label: sourceKind,
        dispatched_quantity: '120',
        received_quantity: '100',
        shortage_quantity: '20',
        output_unit: sourceKind === 'SEWING' ? '套' : undefined
      }
    });
    expect(factsOf('return-facts')).toMatchObject({
      材料来源: sourceKind,
      实发数量: '120 套',
      实收数量: '100 套',
      少回数量: '20 套'
    });
  });

  it('已入库详情按单据的实际属性分列，数量取每条明细', async () => {
    await open();
    await openDetail({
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
    expect(factsOf('record-facts')).toMatchObject({ '材料仓 / 库区': '半成品仓 / 一楼' });
    expect(wrapper.find('[data-testid="placement"]').exists()).toBe(false);
    const table = wrapper.get('[data-testid="receipt-lines"]');
    const columns = headers(table);
    const lines = table.findAll('.el-table__row').map(row => row.findAll('td').map(cell => cell.text()));
    expect(columns).toEqual(expect.arrayContaining(['截面形状', '截面尺寸', '厚度', '下料长度', '部位规格', '数量']));
    expect(lines[0]![columns.indexOf('截面尺寸')]).toBe('17');
    expect(lines[0]![columns.indexOf('下料长度')]).toBe('530 mm');
    expect(lines[0]![columns.indexOf('数量')]).toBe('40,000 支');
    expect(lines[1]![columns.indexOf('下料长度')]).toBe('—');
    expect(lines[1]![columns.indexOf('部位规格')]).toBe('60*60*107');
    expect(columns).not.toContain('硬度');
  });

  it('已入库的两色打开同批明细，原单和库区分行且不能再确认', async () => {
    const parts = ['藏青', '深灰'].map((product_color, index) => ({
      ...record,
      id: `doc-${index}`,
      receipt_number: `RK-${index}`,
      product_color,
      quantity: '10',
      zone: index ? '二楼' : '一楼'
    }));
    const batch: SemiReceiptRecord = {
      ...parts[0]!,
      plan_category: 'SEWING',
      quantity: '20',
      batch_items: parts,
      lines: parts
    };
    listOf([batch]);
    await open();
    expect(listRows()).toHaveLength(1);
    await openDetail(batch);
    const docs = wrapper.get('[data-testid="receipt-batches"]').findAll('.el-table__row');
    expect(docs).toHaveLength(2);
    for (const text of ['RK-0', '藏青', '一楼']) expect(docs[0]!.text()).toContain(text);
    for (const text of ['RK-1', '深灰', '二楼']) expect(docs[1]!.text()).toContain(text);
    expect(wrapper.find('[data-testid="confirm-receipt-in-detail"]').exists()).toBe(false);
  });
});

describe('确认入库', () => {
  it.each(['confirm', 'view'])('待入库入口 %s 先读详情，带出旧单库区并用详情版本确认', async entry => {
    const pending: SemiReceiptRecord = {
      ...record,
      status: 'PENDING',
      stock_movement_id: null,
      etag: '"list-version"'
    };
    listOf([pending]);
    await open();
    expect(listRows()[0]!.text()).toContain('待入库');
    await openDetail(
      {
        ...pending,
        etag: '"detail-version"',
        zone_id: 'zone-1',
        zones: [{ id: 'zone-1', warehouse_id: 'warehouse-1', warehouse: '半成品仓', name: '一楼' }]
      },
      entry
    );
    expect(api.fetchSemiReceiptRecord).toHaveBeenCalledWith(pending.id, 'IN');
    expect(api.confirmInternalReceiptRecord).not.toHaveBeenCalled();
    await confirmButton().trigger('click');
    await flushPromises();
    expect(api.confirmInternalReceiptRecord).toHaveBeenCalledExactlyOnceWith(pending.id, '"detail-version"', 'zone-1');
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    expect(list).toHaveBeenCalledTimes(2);
  });

  it.each(['METAL', 'SEWING'] as const)('为 %s 待入库单选择半成品仓和库区后，用详情版本确认', async category => {
    const pending: SemiReceiptRecord = {
      ...record,
      status: 'PENDING',
      plan_category: category,
      warehouse: '',
      zone: '',
      zone_id: null,
      etag: '"detail-version"',
      zones: [
        { id: 'zone-a', warehouse_id: 'warehouse-a', warehouse: '一仓', name: '一区' },
        { id: 'zone-b', warehouse_id: 'warehouse-b', warehouse: '二仓', name: '二区' }
      ]
    };
    listOf([pending]);
    await open();
    await openDetail(pending, 'confirm');
    expect(Object.keys(factsOf('record-facts'))).toEqual(['入库单号', '产品', '厂内工序', '入库日期', '入库人']);
    expect(confirmButton().attributes('disabled')).toBeDefined();
    await choose('半成品仓', 'warehouse-b');
    expect(
      select('库区')
        .findAllComponents(ElOption)
        .map(option => option.props('value'))
    ).toEqual(['zone-b']);
    await choose('库区', 'zone-b');
    expect(confirmButton().attributes('disabled')).toBeUndefined();
    await confirmButton().trigger('click');
    expect(api.confirmInternalReceiptRecord).toHaveBeenCalledExactlyOnceWith(pending.id, pending.etag, 'zone-b');
  });

  it.each([
    { first: null, second: null, warehouse: '', zone: '' },
    { first: 'z0', second: 'z0', warehouse: 'w0', zone: 'z0' },
    { first: 'z0', second: 'z1', warehouse: 'w0', zone: '' },
    { first: 'z0', second: 'z2', warehouse: '', zone: '' },
    { first: 'z0', second: null, warehouse: '', zone: '' }
  ])('车缝两色原库区 $first 和 $second，顶部统一选择后逐单带版本确认', async ({ first, second, warehouse, zone }) => {
    const parts: SemiReceiptRecord[] = ['藏青', '深灰'].map((product_color, i) => ({
      ...record,
      id: `row-${i}`,
      receipt_id: `original-${i}`,
      receipt_number: `RK-${i}`,
      status: 'PENDING',
      plan_category: 'SEWING',
      product_color,
      quantity: '10',
      etag: `version-${i}`,
      zone_id: i ? second : first
    }));
    const batch: SemiReceiptRecord = {
      ...parts[0]!,
      quantity: '20',
      batch_items: parts,
      lines: parts,
      zones: [
        { id: 'z0', warehouse_id: 'w0', warehouse: '一仓', name: '一楼' },
        { id: 'z1', warehouse_id: 'w0', warehouse: '一仓', name: '二楼' },
        { id: 'z2', warehouse_id: 'w1', warehouse: '二仓', name: '三楼' }
      ]
    };
    listOf([batch]);
    await open();
    await openDetail(batch, 'confirm');
    const table = wrapper.get('[data-testid="receipt-batches"]');
    expect(headers(table)).toEqual(['入库单号', '产品', '产品颜色', '本次入库', '备注']);
    expect(table.findAll('.el-table__row').map(row => row.findAll('td')[2]!.text())).toEqual(['藏青', '深灰']);
    expect(table.findComponent(ElSelect).exists()).toBe(false);
    expect(select('半成品仓').props('modelValue')).toBe(warehouse);
    expect(select('库区').props('modelValue')).toBe(zone);
    expect(confirmButton().attributes('disabled') === undefined).toBe(Boolean(zone));
    if (!zone) {
      await confirmButton().trigger('click');
      expect(api.confirmInternalReceiptBatch).not.toHaveBeenCalled();
      if (first !== second) expect(select('库区').props('placeholder')).toContain('原库区不同');
    }
    await choose('半成品仓', 'w1');
    expect(confirmButton().attributes('disabled')).toBeDefined();
    await choose('库区', 'z2');
    expect(confirmButton().attributes('disabled')).toBeUndefined();
    await confirmButton().trigger('click');
    await flushPromises();
    expect(api.confirmInternalReceiptBatch).toHaveBeenCalledExactlyOnceWith([
      { id: 'original-0', etag: 'version-0', zone_id: 'z2' },
      { id: 'original-1', etag: 'version-1', zone_id: 'z2' }
    ]);
    expect(api.confirmInternalReceiptRecord).not.toHaveBeenCalled();
  });

  it('裁剪同批两色先统一指定库区，再单改一色，按两个原单及版本一次确认', async () => {
    const parts = ['藏青', '深灰'].map((product_color, index) => ({
      ...record,
      id: `r${index}`,
      receipt_number: `RK-${index}`,
      status: 'PENDING',
      product_color,
      etag: `etag-${index}`,
      can_delete: index === 1,
      quantity: '10',
      zone: '',
      warehouse: '',
      zone_id: null
    }));
    const batch: SemiReceiptRecord = {
      ...parts[0]!,
      plan_category: 'CUTTING',
      can_delete: false,
      quantity: '20',
      batch_items: parts,
      lines: parts,
      zones: ['一楼', '二楼'].map((name, index) => ({
        id: `zone-${index}`,
        warehouse_id: 'w',
        warehouse: '裁剪布面仓',
        name
      }))
    };
    listOf([batch]);
    await open();
    await openDetail(batch, 'confirm');
    expect(confirmButton().attributes('disabled')).toBeDefined();
    const table = wrapper.get('[data-testid="receipt-batches"]');
    expect(table.text()).toContain('深灰');
    expect(table.findAll('[data-testid="delete-batch-item"]')).toHaveLength(1);
    await choose('库区', 'zone-0');
    expect(select('深灰库区').props('modelValue')).toBe('zone-0');
    await choose('深灰库区', 'zone-1');
    expect(confirmButton().attributes('disabled')).toBeUndefined();
    await confirmButton().trigger('click');
    await flushPromises();
    expect(api.confirmInternalReceiptBatch).toHaveBeenCalledExactlyOnceWith([
      { id: 'r0', etag: 'etag-0', zone_id: 'zone-0' },
      { id: 'r1', etag: 'etag-1', zone_id: 'zone-1' }
    ]);
    expect(api.confirmInternalReceiptRecord).not.toHaveBeenCalled();
  });

  it.each([null, 'old-zone'])('裁剪待入库原库区为 %s 时，预选裁剪布面仓唯一的库区', async savedZone => {
    const pending: SemiReceiptRecord = {
      ...record,
      status: 'PENDING',
      plan_category: 'CUTTING',
      zone_id: savedZone,
      etag: '"detail-version"',
      zones: [{ id: 'cutting-zone', warehouse_id: 'cutting-warehouse', warehouse: '裁剪布面仓', name: '三楼' }]
    };
    listOf([pending]);
    await open();
    await openDetail(pending, 'confirm');
    expect(select('半成品仓').props('modelValue')).toBe('cutting-warehouse');
    expect(select('库区').props('modelValue')).toBe('cutting-zone');
    await confirmButton().trigger('click');
    expect(api.confirmInternalReceiptRecord).toHaveBeenCalledExactlyOnceWith(pending.id, pending.etag, 'cutting-zone');
  });

  it('打开已被别人确认的单据时，不再显示确认按钮', async () => {
    listOf([{ ...record, status: 'PENDING' }]);
    await open();
    await openDetail(record, 'confirm');
    expect(dialog().text()).toContain('已入库');
    expect(wrapper.find('[data-testid="confirm-receipt-in-detail"]').exists()).toBe(false);
  });

  it('确认失败时弹窗不关，原因显示在弹窗里', async () => {
    const pending: SemiReceiptRecord = {
      ...record,
      status: 'PENDING',
      etag: '"v1"',
      zone_id: 'z',
      zones: [{ id: 'z', warehouse_id: 'w', warehouse: '半成品仓', name: '一楼' }]
    };
    listOf([pending]);
    const failure = new AxiosError('conflict');
    failure.response = { status: 412, data: { error: { message: '单据已变化，请重新打开。' } } } as never;
    vi.mocked(api.confirmInternalReceiptRecord).mockRejectedValue(failure);
    await open();
    await openDetail(pending, 'confirm');
    await confirmButton().trigger('click');
    await flushPromises();
    expect(dialog().text()).toContain('单据已变化，请重新打开。');
    expect(list).toHaveBeenCalledTimes(1);
  });
});

describe('半成品待入库删除', () => {
  const pending = {
    ...record,
    id: 'pending-row',
    receipt_id: 'receipt-1',
    status: 'PENDING',
    can_delete: true,
    etag: '"v1"'
  };

  it('只有查看与删除权限也可读取记录并操作删除', async () => {
    auth.permissions = new Set([
      'inventory.view_internalsemifinishedreceipt',
      'inventory.delete_internalsemifinishedreceipt'
    ]);
    listOf([pending]);
    await open();
    expect(list).toHaveBeenCalledOnce();
    expect(action('delete')).toHaveLength(1);
    expect(action('confirm')).toHaveLength(0);
  });

  it('由后台授权控制删除入口，已入库即使带删除标记也不显示', async () => {
    auth.permissions.clear();
    listOf([pending, { ...pending, id: 'forbidden', can_delete: false }, { ...record, can_delete: true }]);
    await open();
    expect(action('delete')).toHaveLength(1);
  });

  it('确认后删除整张待入库单，携带版本并刷新列表', async () => {
    list.mockResolvedValueOnce({ items: [pending], total: 1 }).mockResolvedValue({ items: [], total: 0 });
    await open();
    await removeRow();
    expect(ElMessageBox.confirm).toHaveBeenCalledWith(
      expect.stringContaining('本单全部明细将删除'),
      '删除待入库记录',
      expect.any(Object)
    );
    expect(api.deleteInternalReceiptRecord).toHaveBeenCalledWith('receipt-1', '"v1"');
    expect(list).toHaveBeenCalledTimes(2);
    expect(listRows()).toHaveLength(0);
  });

  it('取消删除不发请求、不刷新记录', async () => {
    listOf([pending]);
    vi.mocked(ElMessageBox.confirm).mockRejectedValue('cancel');
    await open();
    await removeRow();
    expect(api.deleteInternalReceiptRecord).not.toHaveBeenCalled();
    expect(list).toHaveBeenCalledTimes(1);
  });

  it('列表没带版本号时不删除，只重新读取并提示', async () => {
    listOf([{ ...pending, etag: undefined }]);
    await open();
    await removeRow();
    expect(api.deleteInternalReceiptRecord).not.toHaveBeenCalled();
    expect(list).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain('记录版本缺失，请刷新后重试。');
  });

  it.each([404, 409, 412])('删除返回 %s 时展示原始错误并重新读取当前状态', async status => {
    list.mockResolvedValueOnce({ items: [pending], total: 1 }).mockResolvedValue({ items: [record], total: 1 });
    const failure = new AxiosError('conflict');
    failure.response = { status, data: { error: { message: '该记录已变化，请重新核对。' } } } as never;
    vi.mocked(api.deleteInternalReceiptRecord).mockRejectedValue(failure);
    await open();
    await removeRow();
    expect(list).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain('该记录已变化，请重新核对。');
    expect(listRows()[0]!.text()).toContain('已入库');
  });
});

it('“只看待入库”只用于入库，从菜单角标进来时已经勾上；出库记录没有', async () => {
  auth.permissions = new Set(['inventory.view_internalsemifinishedreceipt']);
  vi.mocked(api.fetchSemiReceiptRecords).mockResolvedValue({ items: [], total: 0 });
  await open('semi-receipt-records', { pending: '1' });
  expect(wrapper.get<HTMLInputElement>('.el-checkbox input').element.checked).toBe(true);
  expect(vi.mocked(api.fetchSemiReceiptRecords).mock.lastCall![0]).toMatchObject({ direction: 'IN', pending: true });
  wrapper.unmount();
  await open('semi-outbound-records');
  expect(wrapper.find('.el-checkbox').exists()).toBe(false);
  expect(vi.mocked(api.fetchSemiReceiptRecords).mock.lastCall![0].pending).toBeUndefined();
});
