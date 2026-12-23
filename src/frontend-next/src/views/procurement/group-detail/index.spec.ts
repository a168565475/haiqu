import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import type { Router } from 'vue-router';
import ElementPlus, { ElMessage, ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as groupsApi from '@/api/purchaseGroups';
import type { PurchaseGroup, PurchaseGroupProgressLine } from '@/types/purchaseGroup';
import GroupDetail from './index.vue';

const auth = vi.hoisted(() => ({ permissions: [] as string[] }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    initialized: true,
    identityReady: true,
    user: { id: 7, is_superuser: false },
    hasPermission: (permission: string) => auth.permissions.includes(permission),
    moduleCan: (permission: string) => auth.permissions.includes(permission)
  })
}));
vi.mock('@/api/purchaseGroups', () => ({
  fetchVersionedPurchaseGroup: vi.fn(),
  completePurchaseGroup: vi.fn(),
  deletePurchaseGroup: vi.fn()
}));
const fetchGroup = vi.mocked(groupsApi.fetchVersionedPurchaseGroup);
const completeGroup = vi.mocked(groupsApi.completePurchaseGroup);
const deleteGroup = vi.mocked(groupsApi.deletePurchaseGroup);

const lineFixture = (number: number) =>
  ({
    id: `group-line-${number}`,
    line_number: number,
    source_unit_text: '个',
    required_quantity: '100.0000',
    purchased_quantity: '150.0000',
    accepted_quantity: '99.9999',
    in_progress_quantity: '50.0001',
    in_progress_bar_count: null,
    progress_percent: '100.0000',
    is_satisfied: false,
    compatibility_issues: [],
    source_snapshot: {
      section_type_snapshot: 'ACCESSORY',
      section_title_snapshot: '辅料',
      category_snapshot: '辅料',
      material_snapshot: '辅料',
      part_name_snapshot: `材料${number}`,
      specification_snapshot: '规格',
      raw_material_snapshot: `YL-${number}`,
      material_attributes_snapshot: {},
      source_unit_text: '个',
      calculation_snapshot: {}
    }
  }) as unknown as PurchaseGroupProgressLine;

const groupFixture = (overrides: Partial<PurchaseGroup> = {}): PurchaseGroup => ({
  id: 'group-1',
  group_number: 'CGZD-1',
  production_task_id: 'task-1',
  product_line_id_snapshot: 'product-1',
  source_bom_id_snapshot: 'bom-1',
  production_task_number_snapshot: 'SC-1',
  sales_order_number_snapshot: 'XS-1',
  customer_name_snapshot: '测试客户',
  source_revision: 'source-v1',
  compatibility_issues: [],
  created_at: '',
  updated_at: '',
  batches: [],
  product: {
    product_line_id: 'product-1',
    product_name: '订单产品',
    specification: '180×80',
    material: '铝合金',
    color_card: '色卡A',
    color_name: '深蓝',
    color_code: 'B12',
    order_quantity: '240.0000',
    order_unit: '套'
  },
  order_delivery_date: '2026-11-20',
  progress: {
    status: 'PURCHASING',
    satisfied_line_count: 0,
    line_count: 2,
    lines: [lineFixture(1), lineFixture(2)]
  },
  ...overrides
});
const batch = (overrides: Partial<PurchaseGroup['batches'][number]> = {}): PurchaseGroup['batches'][number] => ({
  id: 'batch-1',
  order_number: 'CGDD-1',
  batch_number: 1,
  batch_type: 'NORMAL',
  status: 'PURCHASING',
  currency_code_snapshot: 'CNY',
  total_amount: '100',
  ...overrides
});
const completableGroup = (overrides: Partial<PurchaseGroup> = {}) =>
  groupFixture({
    completion: { can_complete: true, blocked_reason: '' },
    display_status: 'PURCHASING',
    batches: [batch({ display_status: 'COMPLETED' })],
    ...overrides
  });
const completedGroup = () =>
  completableGroup({
    display_status: 'COMPLETED',
    manual_completed_at: '2026-11-02T02:30:00Z',
    manual_completed_by_name: '采购员',
    manual_completion_remark: '按实际需求结束',
    completion: { can_complete: false, blocked_reason: '采购需求已手动完成。' }
  });
const deletableGroup = (overrides: Partial<PurchaseGroup> = {}) =>
  groupFixture({
    deletion: { can_delete: true, blocked_reason: '' },
    batches: [batch({ id: 'draft-1', status: 'DRAFT', total_amount: '0' })],
    ...overrides
  });
const httpError = (status: number | undefined, message?: string) => ({
  isAxiosError: true,
  response: { status, data: message ? { error: { message } } : {} }
});
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>(done => {
    resolve = done;
  });
  return { promise, resolve };
}

interface PageState {
  group: PurchaseGroup | null;
  groupEtag: string;
  completionVisible: boolean;
  completionSubmitting: boolean;
  completionRemark: string;
  completionRemarkTooLong: boolean;
  completionError: string;
  completionSuccess: string;
  deleting: boolean;
  deletionError: string;
  load: () => Promise<void>;
  openCompletion: () => Promise<void>;
  closeCompletion: () => void;
  submitCompletion: () => Promise<void>;
  removeGroup: () => Promise<void>;
}

let wrapper: VueWrapper;
let router: Router;
const page = () => wrapper.vm as unknown as PageState;

async function open(group = groupFixture(), url = '/purchase-group-detail/group-1') {
  fetchGroup.mockResolvedValue({ data: group, etag: 'parent-v1' });
  const blank = { render: () => null };
  const names = [
    'purchase-group-detail',
    'packaging-purchase-detail',
    'purchase-orders',
    'packaging-purchases',
    'purchase-order-detail',
    'purchase-order-confirm',
    'packaging-purchase-batch'
  ];
  router = createRouter({
    history: createMemoryHistory(),
    routes: [
      ...names.map(name => ({ path: `/${name}/:id?`, name, component: blank })),
      { path: '/purchase-batch-create/:groupId', name: 'purchase-batch-create', component: blank }
    ]
  });
  await router.push(url);
  wrapper = mount(GroupDetail, { attachTo: document.body, global: { plugins: [router, ElementPlus] } });
  await flushPromises();
  return page();
}

const byTestId = (id: string) => wrapper.find(`[data-testid="${id}"]`);
const disabled = (id: string) => byTestId(id).attributes('disabled') !== undefined;
const tableRows = (id: string) =>
  wrapper
    .get(`[data-testid="${id}"]`)
    .findAll('.el-table__body tbody tr')
    .map(row => row.findAll('td').map(cell => cell.text()));
/** 建议量、累计采购、正在采购、还差、合格入库、进度 */
const quantities = (index: number) => tableRows('progress-table')[index].slice(5);
const location = () => {
  const { name, params, query } = router.currentRoute.value;
  return { name, params, query };
};

beforeEach(() => {
  vi.resetAllMocks();
  localStorage.clear();
  auth.permissions = [
    'procurement.view_purchaseorder',
    'procurement.add_purchaseorder',
    'procurement.delete_purchaseorder',
    'access_control.complete_purchaseorder'
  ];
});
afterEach(() => {
  wrapper.unmount();
  ElMessage.closeAll();
  vi.restoreAllMocks();
});

describe('采购需求资料', () => {
  it('头部和产品表列出单号、来源和产品，不回退到材料行', async () => {
    const group = groupFixture();
    group.progress.lines[0].source_snapshot.product_name_snapshot = '错误的第一款产品';
    await open(group);
    const header = wrapper.get('header').text();
    for (const text of ['CGZD-1', '采购中', 'SC-1', 'XS-1', '测试客户', '2026-11-20', '0 批', '0/2 项']) {
      expect(header).toContain(text);
    }
    expect(tableRows('product-table')).toEqual([['订单产品', '180×80', '色卡A / 深蓝 / B12', '铝合金', '240.0000 套']]);
    expect(wrapper.text()).not.toContain('错误的第一款产品');
  });

  it('产品缺失或属性为空时占位，大数量保留原文', async () => {
    await open(groupFixture({ product: null, order_delivery_date: null }));
    expect(byTestId('product-table').text()).toContain('来源待核对');
    const { product } = groupFixture();
    fetchGroup.mockResolvedValue({
      data: groupFixture({
        products: [
          {
            ...product!,
            specification: '',
            material: '',
            color_card: '',
            color_name: '',
            color_code: '',
            order_quantity: null
          },
          { ...product!, order_quantity: '9007199254740993.1234' }
        ]
      }),
      etag: 'v1'
    });
    await page().load();
    await flushPromises();
    expect(tableRows('product-table')).toEqual([
      ['订单产品', '—', '—', '—', '—'],
      ['订单产品', '180×80', '色卡A / 深蓝 / B12', '铝合金', '9007199254740993.1234 套']
    ]);
  });

  it('旧需求能回看两款产品并跳到合并需求，不能在旧需求另开批次', async () => {
    const { product } = groupFixture();
    await open(
      groupFixture({
        products: [product!, { ...product!, product_line_id: 'p2', color_name: '浅绿', order_quantity: '120' }],
        combined_into_group_id: 'combined-id'
      })
    );
    expect(tableRows('product-table')[1].join()).toContain('浅绿');
    expect(byTestId('purchase-group-add-batch').exists()).toBe(false);
    await byTestId('open-combined-group').trigger('click');
    await flushPromises();
    expect(location()).toMatchObject({ name: 'purchase-group-detail', params: { id: 'combined-id' } });
  });

  it('读取失败可重试，没有权限不请求', async () => {
    fetchGroup.mockRejectedValueOnce(httpError(500, '服务异常'));
    await open();
    expect(wrapper.text()).toContain('服务异常');
    await page().load();
    expect(wrapper.text()).toContain('CGZD-1');
    wrapper.unmount();
    fetchGroup.mockClear();
    auth.permissions = [];
    await open();
    expect(wrapper.text()).toContain('当前账号无权查看采购需求。');
    expect(fetchGroup).not.toHaveBeenCalled();
  });
});

describe('材料采购进度', () => {
  it('各列显示后端数量，还差数量单独成列', async () => {
    const group = groupFixture();
    Object.assign(group.progress.lines[0], { in_progress_quantity: '12.3000', remaining_purchase_quantity: '8.5000' });
    Object.assign(group.progress.lines[1], {
      remaining_purchase_quantity: null,
      progress_percent: '120.0000',
      is_satisfied: true
    });
    await open(group);
    expect(quantities(0)).toEqual(['100 个', '150 个', '12.3 个', '8.5 个', '99.9999 个', '100%']);
    expect(quantities(1)).toEqual(['100 个', '150 个', '50.0001 个', '待核对 个', '99.9999 个', '120%']);
  });

  it('管材使用采购米数，不拿根数顶替；缺还差数量显示破折号', async () => {
    const group = groupFixture();
    Object.assign(group.progress.lines[0], {
      source_unit_text: '米',
      required_quantity: '1000.0000',
      purchased_quantity: '1716.0000',
      accepted_quantity: '686.4000',
      accepted_bar_count: '160',
      in_progress_quantity: '1029.6000',
      in_progress_bar_count: '240'
    });
    Object.assign(group.progress.lines[0].source_snapshot, {
      section_type_snapshot: 'PROFILE',
      raw_bar_length_m: '4.29'
    });
    await open(group);
    expect(quantities(0).slice(0, 5)).toEqual(['1000 米', '1716 米', '1029.6 米', '—', '686.4 米']);
  });

  it('按根收货时正在采购和合格入库用根数，缺根数显示待核对', async () => {
    const group = groupFixture();
    Object.assign(group.progress.lines[0], {
      source_unit_text: '米',
      receipt_quantity_mode: 'ROOTS',
      in_progress_bar_count: '12',
      accepted_bar_count: null
    });
    await open(group);
    expect(quantities(0).slice(0, 5)).toEqual(['100 米', '150 米', '12 根', '—', '待核对']);
  });

  it.each([undefined, null])('正在采购为 %s 时显示待核对，零值保留零', async missing => {
    const group = groupFixture();
    Object.assign(group.progress.lines[0], { in_progress_quantity: missing, in_progress_bar_count: missing });
    group.progress.lines[1].in_progress_quantity = '0.0000';
    await open(group);
    expect(quantities(0)[2]).toBe('待核对 个');
    expect(quantities(1)[2]).toBe('0 个');
  });

  it('来源未知的进度显示来源待核对', async () => {
    const group = groupFixture();
    group.progress.lines[0].progress_percent = null;
    await open(group);
    expect(quantities(0)[5]).toBe('来源待核对');
  });

  it('材料全部改外供和来源缺失分别说明', async () => {
    const empty = { satisfied_line_count: 0, line_count: 0, lines: [] };
    await open(groupFixture({ progress: { status: 'COMPLETED', ...empty } }));
    expect(byTestId('progress-table').text()).toContain('本单材料已全部改为外供');
    wrapper.unmount();
    await open(groupFixture({ progress: { status: 'UNKNOWN', ...empty } }));
    expect(byTestId('progress-table').text()).toContain('暂无材料明细，来源待核对');
  });

  it.each([
    {
      mode: '旧单保存的属性',
      snapshot: {
        material_attributes_snapshot: { fields: [{ key: 'specification', label: '面料规格', value: '旧单600D' }] }
      },
      specification: '旧单600D',
      tooltip: '面料规格旧单600D'
    },
    { mode: '没有属性时的材料字段', snapshot: {}, specification: '规格', tooltip: '材质辅料' },
    {
      mode: '全部缺失',
      snapshot: {
        part_name_snapshot: '',
        material_snapshot: '',
        specification_snapshot: '',
        raw_material_snapshot: ''
      },
      specification: '—',
      tooltip: '暂无物料属性'
    }
  ])('规格和悬停属性的取值顺序：$mode', async ({ snapshot, specification, tooltip }) => {
    const group = groupFixture();
    Object.assign(group.progress.lines[0].source_snapshot, snapshot);
    await open(group);
    expect(tableRows('progress-table')[0][3]).toBe(specification);
    await byTestId('progress-specification').trigger('focus');
    const text = () => document.querySelector('.material-attributes-popper')?.textContent;
    await vi.waitFor(() => expect(text()).toContain(tooltip));
  });

  it('行悬停与键盘焦点可查看采购时冻结的属性和原长', async () => {
    const group = groupFixture();
    Object.assign(group.progress.lines[0].source_snapshot, {
      section_type_snapshot: 'PROFILE',
      raw_bar_length_m: '4.2900',
      material_selection_snapshot: {
        schema_version: 1,
        name: '冻结方管',
        template_key: 'TUBE',
        unit_name: '米',
        attributes: { material: '铁', section_size: '20×20', thickness: '0.8', color: '黑色' },
        color_card: '冻结色卡',
        color_code: 'A01'
      },
      material_attributes_snapshot: { fields: [{ key: 'material', label: '材质', value: '不应使用的旧材质' }] }
    });
    await open(group);
    const row = tableRows('progress-table')[0];
    expect(row[2]).toContain('材料1 + 铁');
    expect(row[3]).toBe('20×20*0.8');
    expect(row[4]).toContain('黑色');
    const tooltip = wrapper
      .findAllComponents({ name: 'ElTooltip' })
      .find(item => item.props('virtualTriggering') === true)!;
    const trigger = byTestId('progress-specification');
    expect(trigger.attributes()).toMatchObject({ tabindex: '0', 'aria-label': '查看材料属性：材料1' });
    await trigger.trigger('focus');
    expect(tooltip.props('visible')).toBe(true);
    const text = () => document.querySelector('.material-attributes-popper')?.textContent ?? '';
    await vi.waitFor(() => expect(text()).toContain('冻结方管'));
    for (const value of ['材质铁', '规格20×20', '厚度0.8', '颜色黑色', '冻结色卡', 'A01', '采购原长4.29 米/根']) {
      expect(text()).toContain(value);
    }
    expect(text()).not.toContain('不应使用的旧材质');
    await trigger.trigger('keydown', { key: 'Escape' });
    expect(tooltip.props('visible')).toBe(false);
    const cell = wrapper.get('[data-testid="progress-table"] tbody td');
    await cell.trigger('mouseenter');
    expect(tooltip.props('visible')).toBe(true);
    await cell.trigger('mouseleave');
    expect(tooltip.props('visible')).toBe(false);
  });
});

describe('采购批次与新增', () => {
  it('优先显示后端入库完成状态，旧数据回退到采购状态，草稿才有编辑入口', async () => {
    const statuses = [
      ['PURCHASING', 'COMPLETED'],
      ['PURCHASING', 'PURCHASING'],
      ['DRAFT', 'DRAFT'],
      ['COMPLETED', undefined],
      ['SUBMITTED', undefined]
    ] as const;
    await open(
      groupFixture({
        batches: statuses.map(([status, display], index) =>
          batch({ id: `batch-${index}`, batch_number: index + 1, status, display_status: display })
        )
      })
    );
    const rows = tableRows('batch-table');
    expect(rows.map(row => row[3])).toEqual(['采购完成', '采购中', '草稿', '采购完成', '已确认']);
    expect(rows[0][4]).toBe('100.00 CNY');
    expect(rows.map(row => row[5].includes('编辑 / 确认'))).toEqual([false, false, true, false, false]);
  });

  it('草稿批次按原会话继续填写', async () => {
    await open(groupFixture({ batches: [batch({ status: 'DRAFT', batch_session_id: 'session-1' })] }));
    await wrapper
      .findAll('button')
      .find(item => item.text() === '继续填写')!
      .trigger('click');
    await flushPromises();
    expect(location()).toEqual({
      name: 'purchase-batch-create',
      params: { groupId: 'group-1' },
      query: { batch_session_id: 'session-1' }
    });
  });

  it.each([
    { status: 'COMPLETED', blocked: false },
    { status: 'UNKNOWN', blocked: true }
  ] as const)('需求状态 $status 控制新增入口', async item => {
    const group = groupFixture();
    group.progress.status = item.status;
    await open(group);
    expect(disabled('purchase-group-add-batch')).toBe(item.blocked);
    expect(wrapper.text().includes('暂不能追加批次')).toBe(item.blocked);
  });

  it('本机有未填完的批次时可继续填写或另开，到期后恢复为新增', async () => {
    vi.useFakeTimers({ toFake: ['Date', 'setTimeout', 'clearTimeout'] });
    try {
      const sessionId = '11111111-1111-4111-8111-111111111111';
      const draft = {
        sessionId,
        batchType: 'NORMAL',
        supplierCategory: null,
        rows: [],
        expiresAt: Date.now() + 60_000
      };
      localStorage.setItem('purchase-batch-drafts:v1:7:group-1', JSON.stringify([draft]));
      await open();
      expect(byTestId('purchase-group-add-batch').text()).toBe('继续填写采购批次');
      expect(wrapper.text()).toContain('另开新批次');
      await byTestId('purchase-group-add-batch').trigger('click');
      await flushPromises();
      expect(location().query).toEqual({ batch_session_id: sessionId });
      await vi.advanceTimersByTimeAsync(60_000);
      expect(byTestId('purchase-group-add-batch').text()).toBe('新增采购批次');
      expect(wrapper.text()).not.toContain('另开新批次');
    } finally {
      vi.useRealTimers();
    }
  });

  it('包材需求走包材接口和包材页面，不读本机草稿', async () => {
    auth.permissions = ['procurement.manage_packagingpurchase'];
    await open(
      deletableGroup({
        completion: { can_complete: true, blocked_reason: '' },
        batches: [batch({ status: 'DRAFT', batch_session_id: 'session-1' })]
      }),
      '/packaging-purchase-detail/group-1'
    );
    expect(fetchGroup).toHaveBeenCalledWith('group-1', undefined, true);
    expect(wrapper.text()).toContain('返回包材采购');
    expect(wrapper.text()).not.toContain('编辑 / 确认');
    completeGroup.mockResolvedValue({ data: completedGroup(), etag: 'v2' });
    await page().openCompletion();
    await page().submitCompletion();
    expect(completeGroup).toHaveBeenCalledWith('group-1', '', 'parent-v1', true);
    await byTestId('purchase-group-add-batch').trigger('click');
    await flushPromises();
    expect(location()).toMatchObject({ name: 'packaging-purchase-batch', query: { group_ids: ['group-1'] } });
  });
});

describe('采购总单手动完成', () => {
  it('没有权限或旧数据不给完成条件时，不提供入口也不写入', async () => {
    let vm = await open(groupFixture());
    expect(byTestId('purchase-group-complete').exists()).toBe(false);
    wrapper.unmount();
    auth.permissions = ['procurement.view_purchaseorder'];
    vm = await open(completableGroup());
    expect(byTestId('purchase-group-complete').exists()).toBe(false);
    fetchGroup.mockClear();
    await vm.openCompletion();
    await vm.submitCompletion();
    expect(fetchGroup).not.toHaveBeenCalled();
    expect(completeGroup).not.toHaveBeenCalled();
  });

  it('按服务端原因禁用', async () => {
    const reason = '仍有质检未完成。';
    const vm = await open(completableGroup({ completion: { can_complete: false, blocked_reason: reason } }));
    expect(disabled('purchase-group-complete')).toBe(true);
    const tooltips = wrapper.findAllComponents({ name: 'ElTooltip' });
    expect(tooltips.some(item => item.props('content') === reason && item.props('disabled') === false)).toBe(true);
    await vm.openCompletion();
    expect(vm.completionVisible).toBe(false);
  });

  it('打开前重读条件与版本，取消不会提交', async () => {
    const vm = await open(completableGroup());
    fetchGroup.mockResolvedValueOnce({ data: completableGroup(), etag: 'parent-v2' });
    await byTestId('purchase-group-complete').trigger('click');
    await flushPromises();
    expect(vm.groupEtag).toBe('parent-v2');
    expect(document.body.textContent).toContain('材料进度保留实际入库情况，完成后仍可新增采购批次');
    vm.closeCompletion();
    await flushPromises();
    expect(vm.completionVisible).toBe(false);
    expect(completeGroup).not.toHaveBeenCalled();
  });

  it.each(['blocked', 'missing-etag'])('最新条件 %s 时不开确认弹窗', async mode => {
    const vm = await open(completableGroup());
    fetchGroup.mockResolvedValueOnce(
      mode === 'blocked'
        ? {
            data: completableGroup({ completion: { can_complete: false, blocked_reason: '新增质检待处理。' } }),
            etag: 'v2'
          }
        : { data: completableGroup(), etag: '' }
    );
    await vm.openCompletion();
    expect(vm.completionVisible).toBe(false);
    expect(wrapper.text()).toContain(mode === 'blocked' ? '新增质检待处理' : '未取得最新版本');
  });

  it('打开前读取失败可重试，不提交', async () => {
    const vm = await open(completableGroup());
    fetchGroup.mockRejectedValueOnce(new Error('offline'));
    await vm.openCompletion();
    expect(vm.completionError).toContain('读取失败');
    expect(vm.completionVisible).toBe(false);
    await vm.openCompletion();
    expect(vm.completionVisible).toBe(true);
    expect(completeGroup).not.toHaveBeenCalled();
  });

  it('完成后只更新状态与记录，进度和批次不变，仍可新增', async () => {
    const vm = await open(completableGroup());
    fetchGroup.mockResolvedValueOnce({ data: completableGroup(), etag: 'parent-v2' });
    completeGroup.mockResolvedValueOnce({ data: completedGroup(), etag: 'parent-v3' });
    await vm.openCompletion();
    const before = [tableRows('progress-table'), tableRows('batch-table')];
    vm.completionRemark = '  按实际需求结束  ';
    await flushPromises();
    document.querySelector<HTMLElement>('[data-testid="purchase-group-completion-submit"]')!.click();
    await flushPromises();
    expect(completeGroup).toHaveBeenCalledWith('group-1', '按实际需求结束', 'parent-v2');
    expect(vm.groupEtag).toBe('parent-v3');
    expect(vm.completionVisible).toBe(false);
    expect([tableRows('progress-table'), tableRows('batch-table')]).toEqual(before);
    expect(wrapper.get('header').text()).toContain('采购完成');
    const record = wrapper.get('[aria-label="完成记录"]').text();
    for (const text of ['采购员', '2026-11-02 10:30', '按实际需求结束']) expect(record).toContain(text);
    expect(disabled('purchase-group-add-batch')).toBe(false);
    expect(disabled('purchase-group-complete')).toBe(true);
  });

  it('空备注可提交，超过 2000 字不可提交', async () => {
    const vm = await open(completableGroup());
    await vm.openCompletion();
    vm.completionRemark = '文'.repeat(2001);
    await vm.submitCompletion();
    expect(vm.completionRemarkTooLong).toBe(true);
    expect(completeGroup).not.toHaveBeenCalled();
    vm.completionRemark = '文'.repeat(2000);
    expect(vm.completionRemarkTooLong).toBe(false);
    vm.completionRemark = '   ';
    completeGroup.mockResolvedValueOnce({ data: completedGroup(), etag: 'v2' });
    await vm.submitCompletion();
    expect(completeGroup).toHaveBeenCalledWith('group-1', '', 'parent-v1');
  });

  it('提交中阻止重复点击、关闭和刷新', async () => {
    const vm = await open(completableGroup());
    await vm.openCompletion();
    const request = deferred<{ data: PurchaseGroup; etag: string }>();
    completeGroup.mockReturnValueOnce(request.promise);
    const pending = vm.submitCompletion();
    await vm.submitCompletion();
    vm.closeCompletion();
    await vm.load();
    expect(completeGroup).toHaveBeenCalledTimes(1);
    expect(vm.completionVisible).toBe(true);
    expect(fetchGroup).toHaveBeenCalledTimes(2);
    request.resolve({ data: completedGroup(), etag: 'v2' });
    await pending;
    expect(vm.completionSubmitting).toBe(false);
  });

  it('412 读取新版本并保留备注，只在用户再次确认时提交', async () => {
    const vm = await open(completableGroup());
    await vm.openCompletion();
    vm.completionRemark = '人工说明';
    completeGroup.mockRejectedValueOnce(httpError(412));
    fetchGroup.mockResolvedValueOnce({ data: completableGroup({ group_number: 'CGZD-新' }), etag: 'parent-v2' });
    await vm.submitCompletion();
    expect(completeGroup).toHaveBeenCalledTimes(1);
    expect(vm).toMatchObject({ completionVisible: true, completionRemark: '人工说明', groupEtag: 'parent-v2' });
    expect(vm.completionError).toContain('再次确认');
    expect(wrapper.text()).toContain('CGZD-新');
    completeGroup.mockResolvedValueOnce({ data: completedGroup(), etag: 'parent-v3' });
    await vm.submitCompletion();
    expect(completeGroup).toHaveBeenLastCalledWith('group-1', '人工说明', 'parent-v2');
  });

  it('冲突刷新后不可完成则保留原因和备注，阻止重试', async () => {
    const vm = await open(completableGroup());
    await vm.openCompletion();
    vm.completionRemark = '保留说明';
    completeGroup.mockRejectedValueOnce(httpError(409));
    fetchGroup.mockResolvedValueOnce({ data: completedGroup(), etag: 'parent-v2' });
    await vm.submitCompletion();
    await vm.submitCompletion();
    expect(vm.completionError).toBe('采购需求已手动完成。');
    expect(vm.completionRemark).toBe('保留说明');
    expect(completeGroup).toHaveBeenCalledTimes(1);
  });

  it.each([403, 404, 503])('写入错误 %s 不假成功、不自动重试，备注保留', async status => {
    const vm = await open(completableGroup());
    await vm.openCompletion();
    vm.completionRemark = '保留说明';
    completeGroup.mockRejectedValueOnce(httpError(status, '请求未完成。'));
    await vm.submitCompletion();
    await vm.submitCompletion();
    expect(vm).toMatchObject({ completionSuccess: '', completionRemark: '保留说明', groupEtag: '' });
    expect(vm.completionError).toBe('请求未完成。 请关闭弹窗并刷新后核对，备注已保留。');
    expect(completeGroup).toHaveBeenCalledTimes(1);
  });

  it('412 后刷新失败保留备注并禁止旧版本重试', async () => {
    const vm = await open(completableGroup());
    await vm.openCompletion();
    vm.completionRemark = '保留说明';
    completeGroup.mockRejectedValueOnce(httpError(412));
    fetchGroup.mockRejectedValueOnce(new Error('offline'));
    await vm.submitCompletion();
    await vm.submitCompletion();
    expect(vm.groupEtag).toBe('');
    expect(vm.completionError).toContain('最新信息读取失败');
    expect(vm.completionRemark).toBe('保留说明');
    expect(completeGroup).toHaveBeenCalledTimes(1);
  });

  it.each(['open', 'submit'])('%s 的迟到响应不覆盖切换后的需求', async phase => {
    const vm = await open(completableGroup());
    const request = deferred<{ data: PurchaseGroup; etag: string }>();
    let pending: Promise<void>;
    if (phase === 'submit') {
      await vm.openCompletion();
      completeGroup.mockReturnValueOnce(request.promise);
      pending = vm.submitCompletion();
    } else {
      fetchGroup.mockReturnValueOnce(request.promise);
      pending = vm.openCompletion();
    }
    fetchGroup.mockResolvedValue({ data: completableGroup({ id: 'group-2' }), etag: 'other-v1' });
    await router.push('/purchase-group-detail/group-2');
    await flushPromises();
    request.resolve({ data: completedGroup(), etag: 'stale-v2' });
    await pending;
    expect(vm.group?.id).toBe('group-2');
    expect(vm).toMatchObject({ groupEtag: 'other-v1', completionVisible: false, completionSuccess: '' });
  });
});

describe('删除采购总单与未确认草稿', () => {
  const mockConfirm = () => vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);

  it('缺删除条件、被拦截或没有权限时不放行', async () => {
    let vm = await open(groupFixture());
    expect(disabled('purchase-group-delete')).toBe(true);
    await vm.removeGroup();
    wrapper.unmount();
    vm = await open(deletableGroup({ deletion: { can_delete: false, blocked_reason: '已有已确认批次，不能删除。' } }));
    expect(disabled('purchase-group-delete')).toBe(true);
    await vm.removeGroup();
    wrapper.unmount();
    auth.permissions = ['procurement.view_purchaseorder'];
    vm = await open(deletableGroup());
    expect(byTestId('purchase-group-delete').exists()).toBe(false);
    await vm.removeGroup();
    expect(fetchGroup).toHaveBeenCalledTimes(3);
    expect(deleteGroup).not.toHaveBeenCalled();
  });

  it('确认前重读总单，取消只保留页面', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValue('cancel');
    const vm = await open(deletableGroup());
    await vm.removeGroup();
    expect(fetchGroup).toHaveBeenCalledTimes(2);
    expect(confirm).toHaveBeenCalledWith(
      expect.stringContaining('及其未确认草稿批次'),
      '删除采购需求',
      expect.objectContaining({ confirmButtonText: '确认删除', cancelButtonText: '取消' })
    );
    expect(deleteGroup).not.toHaveBeenCalled();
    expect(vm.deletionError).toBe('');
    expect(location().name).toBe('purchase-group-detail');
  });

  it('使用重读版本删除一次，成功返回列表', async () => {
    mockConfirm();
    const vm = await open(deletableGroup());
    fetchGroup.mockResolvedValueOnce({ data: deletableGroup(), etag: 'parent-v2' });
    const request = deferred<undefined>();
    deleteGroup.mockReturnValueOnce(request.promise);
    const pending = vm.removeGroup();
    await flushPromises();
    await vm.removeGroup();
    await vm.load();
    expect(deleteGroup).toHaveBeenCalledTimes(1);
    expect(deleteGroup).toHaveBeenCalledWith('group-1', 'parent-v2');
    request.resolve(undefined);
    await pending;
    expect(vm.group).toBeNull();
    expect(vm.deleting).toBe(false);
    await flushPromises();
    expect(location()).toMatchObject({ name: 'purchase-orders', query: { view: 'groups' } });
  });

  it.each([409, 412])('冲突 %s 重读条件而不自动重试，再点击必须再次确认', async status => {
    const confirm = mockConfirm();
    const vm = await open(deletableGroup());
    deleteGroup.mockRejectedValueOnce(httpError(status, '采购需求已有变化。'));
    fetchGroup.mockResolvedValue({ data: deletableGroup(), etag: 'parent-v2' });
    await vm.removeGroup();
    expect(deleteGroup).toHaveBeenCalledTimes(1);
    expect(vm.groupEtag).toBe('parent-v2');
    expect(byTestId('purchase-group-delete-error').text()).toContain('采购需求已有变化。 已读取最新信息，请重新点击');
    deleteGroup.mockResolvedValueOnce(undefined);
    await vm.removeGroup();
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(deleteGroup).toHaveBeenCalledTimes(2);
  });

  it('冲突后出现已确认批次则保留原因并禁止再次删除', async () => {
    mockConfirm();
    const vm = await open(deletableGroup());
    const blocked = deletableGroup({ deletion: { can_delete: false, blocked_reason: '已有已确认批次，不能删除。' } });
    deleteGroup.mockRejectedValueOnce(httpError(409));
    fetchGroup
      .mockResolvedValueOnce({ data: deletableGroup(), etag: 'parent-v2' })
      .mockResolvedValueOnce({ data: blocked, etag: 'parent-v3' });
    await vm.removeGroup();
    await vm.removeGroup();
    expect(vm.deletionError).toBe('已有已确认批次，不能删除。');
    expect(deleteGroup).toHaveBeenCalledTimes(1);
  });

  it.each([
    { phase: 'read', message: '读取失败', asked: 0 },
    { phase: 'version', message: '采购需求版本信息缺失，请刷新后重试。', asked: 0 },
    { phase: 'delete', message: '删除请求失败', asked: 1 },
    { phase: 'refresh', message: '采购需求已变化，但最新信息读取失败。请刷新后重新确认删除。', asked: 1 }
  ])('$phase 失败保留页面及错误，不假成功', async ({ phase, message, asked }) => {
    const confirm = mockConfirm();
    const vm = await open(deletableGroup());
    if (phase === 'read') fetchGroup.mockRejectedValueOnce(new Error('读取失败'));
    if (phase === 'version') fetchGroup.mockResolvedValueOnce({ data: deletableGroup(), etag: '' });
    if (phase === 'delete') deleteGroup.mockRejectedValueOnce(new Error('删除请求失败'));
    if (phase === 'refresh') {
      deleteGroup.mockRejectedValueOnce(httpError(412));
      fetchGroup
        .mockResolvedValueOnce({ data: deletableGroup(), etag: 'parent-v2' })
        .mockRejectedValueOnce(new Error('offline'));
    }
    await vm.removeGroup();
    expect(vm.group?.id).toBe('group-1');
    expect(vm).toMatchObject({ deletionError: message, groupEtag: '', deleting: false });
    expect(confirm).toHaveBeenCalledTimes(asked);
    expect(deleteGroup).toHaveBeenCalledTimes(asked);
    expect(location().name).toBe('purchase-group-detail');
  });

  it('切换详情后迟到的删除响应不能清空新需求或跳转', async () => {
    mockConfirm();
    const vm = await open(deletableGroup());
    const request = deferred<undefined>();
    deleteGroup.mockReturnValueOnce(request.promise);
    const pending = vm.removeGroup();
    await flushPromises();
    fetchGroup.mockResolvedValue({ data: deletableGroup({ id: 'group-2' }), etag: 'other-v1' });
    await router.push('/purchase-group-detail/group-2');
    await flushPromises();
    request.resolve(undefined);
    await pending;
    expect(vm.group?.id).toBe('group-2');
    expect(vm.groupEtag).toBe('other-v1');
    expect(location()).toMatchObject({ name: 'purchase-group-detail', params: { id: 'group-2' } });
  });
});
