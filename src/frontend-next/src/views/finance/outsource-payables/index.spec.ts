import type { Component } from 'vue';
import { flushPromises } from '@vue/test-utils';
import { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { apiClient } from '@/api/request';
import type { ManualPayableCandidate, OutsourcePayableDetail as Payable } from '@/types/financeOutsourcePayables';
import { mountFinance } from '../shared/spec-support';
import FinanceOutsourcePayablesView from './index.vue';
import OutsourcePayableDetail from './modules/detail-dialog.vue';

vi.mock('@/api/request', () => ({ apiClient: { get: vi.fn(), post: vi.fn(), patch: vi.fn() } }));
const { permissions } = vi.hoisted(() => ({ permissions: new Set<string>() }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { is_superuser: false }, hasPermission: (p: string) => permissions.has(p) })
}));
const base = '/api/v1/finance/outsource-payables/';
const direct: Payable = {
  id: 'ap-1',
  number: 'WFYF1',
  source_kind: 'DIRECT',
  source_id: 'batch',
  source_line_id: 'line',
  source_number: 'JJ1',
  order_id: 'print',
  order_number: 'SY1',
  production_task_id: 'task',
  production_task_number: 'HT001',
  factory_id: 'printer',
  factory_name: '甲丝印厂',
  product_name: '折叠椅',
  part_name: '椅面',
  craft_name: '丝印',
  unit: '片',
  quantity: '100.0000',
  business_date: '2026-12-31',
  business_month: '2026-12',
  price_unit: 'PIECE',
  unit_area_sqm: null,
  reference_unit_price: '0.5000',
  unit_price: null,
  amount: null,
  status: 'WAITING_PRICE',
  payment_term_months: null,
  due_month: null,
  adjustment_of_id: null,
  prior_quantity: '0',
  prior_amount: '0',
  confirmed_by_name: '',
  confirmed_at: null,
  etag: '"v1"',
  coverage_reference: '',
  coverage_quantity: '0',
  coverage_amount: '0',
  paper_coverage_difference: null,
  manual_coverage_difference: null,
  offset_amount: null,
  remaining_amount: null,
  manual_candidates: [],
  manual_coverage_quantity: '0',
  manual_coverage_amount: '0',
  source_snapshot: {
    source_order_kind: 'DIRECT',
    actor_name: '吴杰',
    dispatched_quantity: '100',
    billing_factory_id: 'printer',
    billing_unit_area_sqm: null,
    receiver_factory_name: '乙车缝厂',
    sewing_order_number: 'CF1',
    craft_id: 'craft'
  }
};
const manual: ManualPayableCandidate = {
  id: 'manual',
  etag: '"m1"',
  number: 'SL01',
  line_number: 1,
  item_name: '丝印费',
  unit: '片',
  quantity: '100',
  amount: '50',
  decision: '',
  covered_quantity: null,
  covered_amount: null,
  status: 'DRAFT',
  editable: true
};
const stubs = { AppWindowDialog: { template: '<div><slot/><slot name="footer"/></div>' }, RouterLink: true };
const names = ['finance-supplier-ledger', 'cut-piece-printing-detail', 'workshop-outsourcing-tube-detail'];
const mountPage = (url?: string) => mountFinance(FinanceOutsourcePayablesView, { url, names, stubs });

beforeEach(() => {
  vi.resetAllMocks();
  permissions.clear();
  permissions.add('finance.view_outsourcepayable');
});
afterEach(() => {
  vi.restoreAllMocks();
});
function detailApi(row: Payable) {
  vi.mocked(apiClient.get).mockResolvedValue({ data: { data: row } });
}
async function open(row = direct) {
  detailApi(row);
  const { wrapper } = await mountFinance(OutsourcePayableDetail as Component, { props: { id: row.id }, names, stubs });
  return wrapper;
}

it('列表按任务号和状态查询；没有财务查看权时隐藏财务数据', async () => {
  vi.mocked(apiClient.get).mockResolvedValue({ data: { data: [direct], meta: { total: 1 } } });
  const { wrapper: w } = await mountPage();
  try {
    await flushPromises();
    expect(w.text()).toContain('HT001');
    await w.get('input[aria-label="搜索外发应付"]').setValue('SY1');
    await w.get('form[role="search"]').trigger('submit');
    await w
      .findAll('button')
      .find(b => b.text() === '待财务确认')!
      .trigger('click');
    expect(apiClient.get).toHaveBeenLastCalledWith(base, {
      params: expect.objectContaining({ q: 'SY1', page: 1, status: 'WAITING_FINANCE_CONFIRM' })
    });
  } finally {
    w.unmount();
  }
  permissions.clear();
  vi.mocked(apiClient.get).mockClear();
  const { wrapper: denied } = await mountPage();
  try {
    expect(denied.text()).toContain('没有外发应付查看权限');
    expect(apiClient.get).not.toHaveBeenCalled();
  } finally {
    denied.unmount();
  }
});

it('筛不到外发业务单时可清除筛选，本来没有时引导查看历史货款', async () => {
  vi.mocked(apiClient.get).mockResolvedValue({ data: { data: [], meta: { total: 0 } } });
  const { wrapper: w } = await mountPage();
  const button = (label: string) => w.findAll('button').find(b => b.text() === label);
  try {
    await flushPromises();
    expect(w.text()).toContain('暂无外发业务单');
    expect(button('重置')).toBeDefined();
    await w.get('input[aria-label="搜索外发应付"]').setValue('查不到');
    expect(w.text()).toContain('暂无外发业务单');
    await w.get('form[role="search"]').trigger('submit');
    await flushPromises();
    expect(apiClient.get).toHaveBeenLastCalledWith(base, { params: expect.objectContaining({ q: '查不到' }) });
    expect(w.text()).toContain('没有匹配的外发业务单');
    await button('清除筛选')!.trigger('click');
    await flushPromises();
    expect(apiClient.get).toHaveBeenLastCalledWith(base, { params: expect.objectContaining({ q: undefined }) });
    expect(w.text()).toContain('暂无外发业务单');
  } finally {
    w.unmount();
  }
});

it('普通财务可读交接人、丝印厂、车缝厂、交接原数和跨月归属，不开放源单办理', async () => {
  const w = await open(direct);
  try {
    for (const info of [
      '吴杰',
      '甲丝印厂',
      '乙车缝厂',
      '交接数量100 片',
      '2026-12-31',
      '归属月份2026-12',
      'SY1',
      'CF1'
    ])
      expect(w.text()).toContain(info);
    expect(w.find('router-link-stub').exists()).toBe(false);
    expect(w.find('input[aria-label="核定单价"]').exists()).toBe(false);
    expect(w.text()).not.toContain('保存核价');
  } finally {
    w.unmount();
  }
});

it('核价只提交本笔价格并携带版本，单独财务确认按核定金额提交', async () => {
  permissions.add('finance.change_outsourcepayable');
  permissions.add('finance.confirm_outsourcepayable');
  const priced: Payable = {
    ...direct,
    status: 'WAITING_FINANCE_CONFIRM',
    unit_price: '0.5000',
    amount: '50.00',
    etag: '"v2"'
  };
  vi.mocked(apiClient.patch).mockResolvedValue({ data: { data: priced } });
  vi.mocked(apiClient.post).mockResolvedValue({ data: { data: { ...priced, status: 'WAITING_PAYMENT' } } });
  vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as Awaited<ReturnType<typeof ElMessageBox.confirm>>);
  const w = await open();
  try {
    expect((w.get('input[aria-label="核定单价"]').element as HTMLInputElement).value).toBe('0.5');
    await w
      .findAll('button')
      .find(b => b.text() === '保存核价')!
      .trigger('click');
    await flushPromises();
    expect(apiClient.patch).toHaveBeenCalledWith(
      `${base}ap-1/pricing/`,
      { unit_price: '0.5' },
      { headers: { 'If-Match': '"v1"' } }
    );
    await w
      .findAll('button')
      .find(b => b.text() === '财务确认')!
      .trigger('click');
    await flushPromises();
    expect(apiClient.post).toHaveBeenCalledWith(`${base}ap-1/confirm/`, {}, { headers: { 'If-Match': '"v2"' } });
    expect(w.text()).toContain('待付款');
  } finally {
    w.unmount();
  }
});

it('回仓只呈现原实收和合格数；喷塑缺面积时先补本笔面积，版本冲突后须重读', async () => {
  permissions.add('finance.change_outsourcepayable');
  const returned: Payable = {
    ...direct,
    source_kind: 'QUALITY',
    quantity: '80',
    price_unit: 'SQUARE_METER',
    reference_unit_price: '8',
    source_snapshot: {
      ...direct.source_snapshot,
      source_order_kind: 'PLAN',
      received_quantity: '82',
      defective_quantity: '2',
      accepted_quantity: '80',
      checked_by_name: '品质员'
    }
  };
  vi.mocked(apiClient.patch).mockRejectedValue({ isAxiosError: true, response: { status: 412 } });
  const w = await open(returned);
  try {
    expect(w.text()).toContain('合格数 / 不良数80 / 2');
    expect(
      w
        .findAll('button')
        .find(b => b.text() === '保存核价')!
        .attributes('disabled')
    ).toBeDefined();
    await w.get('input[aria-label="单支面积"]').setValue('0.25');
    await w
      .findAll('button')
      .find(b => b.text() === '保存核价')!
      .trigger('click');
    await flushPromises();
    expect(apiClient.patch).toHaveBeenCalledWith(
      `${base}ap-1/pricing/`,
      { unit_price: '8', unit_area_sqm: '0.25' },
      expect.anything()
    );
    expect(w.text()).toContain('原记录已经更新');
    expect(
      w
        .findAll('button')
        .find(b => b.text() === '保存核价')!
        .attributes('disabled')
    ).toBeDefined();
  } finally {
    w.unmount();
  }
});

it('已确认单仅允许对新手录草稿单独核对，明确选同笔及填写部分重合才提交', async () => {
  permissions.add('finance.change_outsourcepayable');
  const confirmed: Payable = {
    ...direct,
    status: 'WAITING_PAYMENT',
    amount: '50.00',
    unit_price: '0.5',
    manual_candidates: [manual]
  };
  vi.mocked(apiClient.patch).mockResolvedValue({ data: { data: confirmed } });
  const w = await open(confirmed);
  try {
    const save = w.findAll('button').find(b => b.text() === '保存手录核对')!;
    expect(save.attributes('disabled')).toBeDefined();
    expect(w.find('input[aria-label="核定单价"]').exists()).toBe(false);
    w.getComponent({ name: 'ElSelect' }).vm.$emit('update:modelValue', 'COVER');
    await flushPromises();
    await vi.waitFor(() => expect(w.find('input[aria-label="手录重合数量"]').exists()).toBe(true));
    await w.get('input[aria-label="手录重合数量"]').setValue('20');
    expect(save.attributes('disabled')).toBeDefined();
    await w.get('input[aria-label="手录重合金额"]').setValue('10');
    await w.get('input[aria-label="手录重合数量"]').setValue('0.5');
    expect(save.attributes('disabled')).toBeDefined();
    await w.get('input[aria-label="手录重合数量"]').setValue('20');
    await save.trigger('click');
    await flushPromises();
    expect(apiClient.patch).toHaveBeenCalledWith(
      `${base}ap-1/manual-review/`,
      { manual_reviews: [{ id: 'manual', manual_etag: '"m1"', decision: 'COVER', quantity: '20', amount: '10' }] },
      { headers: { 'If-Match': '"v1"' } }
    );
  } finally {
    w.unmount();
  }
});

it('已核价行仍有待核手录时保留原金额并提示先处理，确认岗不能越权核价', async () => {
  permissions.add('finance.confirm_outsourcepayable');
  const w = await open({
    ...direct,
    amount: '50.00',
    unit_price: '0.5',
    status: 'WAITING_FINANCE_CONFIRM',
    manual_candidates: [manual]
  });
  try {
    const confirm = w.findAll('button').find(b => b.text() === '财务确认')!;
    expect(confirm.attributes('disabled')).toBeDefined();
    expect(w.text()).toContain('还有手录明细待核对');
    expect(w.text()).toContain('50.00 元');
    expect(w.find('input[aria-label="核定单价"]').exists()).toBe(false);
    expect(apiClient.post).not.toHaveBeenCalled();
  } finally {
    w.unmount();
  }
});

it('旧账与手录的覆盖差额方向相反也分别呈现', async () => {
  const w = await open({ ...direct, paper_coverage_difference: '2.00', manual_coverage_difference: '-2.00' });
  try {
    expect(w.text()).toContain('旧账凭证与核价的覆盖金额相差 2.00 元');
    expect(w.text()).toContain('财务手录与核价的覆盖金额相差 -2.00 元');
  } finally {
    w.unmount();
  }
});

it('从抵账或往来打开原应付，可核对净额、抵账和剩余款并关闭详情', async () => {
  const paid: Payable = {
    ...direct,
    status: 'WAITING_PAYMENT',
    amount: '192.00',
    offset_amount: '100.00',
    remaining_amount: '92.00'
  };
  vi.mocked(apiClient.get).mockImplementation(async url =>
    url === base ? { data: { data: [], meta: { total: 0 } } } : { data: { data: paid } }
  );
  const { wrapper, router } = await mountPage(`/list?payable_id=${paid.id}`);
  try {
    await flushPromises();
    const dialog = wrapper.getComponent(OutsourcePayableDetail);
    for (const field of ['应付金额192.00 元', '累计抵账100.00 元', '剩余可付92.00 元'])
      expect(dialog.text()).toContain(field);
    dialog.vm.$emit('close');
    await flushPromises();
    expect(router.currentRoute.value.query.payable_id).toBeUndefined();
    expect(wrapper.findComponent(OutsourcePayableDetail).exists()).toBe(false);
  } finally {
    wrapper.unmount();
  }
});
