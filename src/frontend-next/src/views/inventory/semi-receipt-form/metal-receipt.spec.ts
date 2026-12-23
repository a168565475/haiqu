import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElMessage } from 'element-plus';
import { AxiosError, CanceledError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/internalReceipts';
import type {
  InternalReceiptResult,
  MetalReceiptLine,
  MetalReceiptPayload,
  MetalReceiptPreview,
  ReceiptPayload
} from '@/types/internalReceipt';
import MetalInternalReceiptView from './modules/metal-receipt.vue';

const access = vi.hoisted(() => ({ allowed: true }));
const route = vi.hoisted(() => ({ query: {} as Record<string, string> }));
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ push: vi.fn(), back: vi.fn() }) }));
const identity = vi.hoisted(() => ({
  user: { id: 7, is_superuser: false },
  initialized: true,
  identityReady: true,
  identityGeneration: 0,
  identityRequestGeneration: 0,
  hasPermission: () => access.allowed
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => identity }));
vi.mock('@/api/internalReceipts', () => ({
  fetchMetalReceiptPreview: vi.fn(),
  confirmInternalReceipt: vi.fn(),
  findInternalReceipt: vi.fn()
}));
vi.mock('element-plus', async original => ({
  ...(await original<typeof import('element-plus')>()),
  ElMessage: { closeAll: vi.fn(), warning: vi.fn(), success: vi.fn() }
}));

const pendingKey = 'internal-receipt-pending:plan-1:METAL:user:7';
const line: MetalReceiptLine = {
  bom_line_id: 'front',
  component_identity: 'front-id',
  component_key: 'front-key',
  usage: '2',
  stage: '金工完成',
  specification: '圆管Φ22',
  attributes: {
    part_name: '前腿管',
    category: '型材',
    material: 'Q195',
    color: '本色',
    unit_name: '支',
    tube_thickness: '0.8',
    cutting_length_mm: 650
  },
  required: '200',
  received: '10',
  can_receive: '80',
  metal_processing: {
    basis_ready: true,
    blockers: [],
    as_of: '2026-09-29',
    issued: '200',
    reported_minimum: '100',
    dispatched: '0',
    reserved: '10',
    first_output_limit: '100',
    current_remaining: '80',
    can_receive: '80',
    future_blockers: [],
    operations: [
      {
        name: '切管',
        quantity: '120.0000',
        work_item_id: 'work-cut',
        operation_id: 'cut',
        scheme_id: 'scheme',
        scheme_revision: 2
      },
      {
        name: '弯管',
        quantity: '100',
        work_item_id: 'work-bend',
        operation_id: 'bend',
        scheme_id: 'scheme',
        scheme_revision: 2
      }
    ],
    schemes: [
      {
        id: 'scheme',
        scheme_number: 'GJ-actual',
        version: 2,
        status: 'APPROVED',
        effective_from: '2026-09-28',
        effective_to: null
      }
    ]
  }
};
function anotherLine(id: string, name: string): MetalReceiptLine {
  const copy = structuredClone(line);
  return {
    ...copy,
    bom_line_id: id,
    component_identity: `${id}-id`,
    attributes: { ...copy.attributes, part_name: name }
  };
}
const preview: MetalReceiptPreview = {
  schedule_product_id: 'plan-1',
  plan_category: 'METAL',
  etag: '"revision-1"',
  production_order: 'SC-actual',
  order_number: 'DD-actual',
  schedule_number: 'PC-actual',
  product: '真实测试产品',
  product_number: 'CP-actual',
  item_number: 'HT-actual',
  product_unit: '把',
  product_color: '黑色',
  order_quantity: '100',
  actor: '当前仓管',
  receipt_date: '2026-09-29',
  excluded: [],
  zones: [
    { id: 'zone-1', warehouse_id: 'warehouse-1', warehouse: '半成品仓', name: 'A区' },
    { id: 'zone-2', warehouse_id: 'warehouse-2', warehouse: '备用仓', name: 'B区' }
  ],
  lines: [line, anotherLine('rear', '后腿管'), anotherLine('arm', '扶手管')],
  metal_processing: { as_of: '2026-09-29', blockers: [], future_blockers: [] }
};
const result: InternalReceiptResult = {
  receipt_id: 'receipt-real',
  receipt_number: 'RK-real-response',
  record_ids: ['record-real'],
  status: 'PENDING',
  replayed: false
};
const httpError = (status: number) =>
  Object.assign(new AxiosError('接口错误'), { response: { status, data: { error: { message: `状态 ${status}` } } } });
interface ViewModel {
  rows: Array<MetalReceiptLine & { quantity: string }>;
  remark: string;
  dialog: string;
  error: string;
  preview: MetalReceiptPreview | null;
  pending: { payload: MetalReceiptPayload; etag: string } | null;
  confirmReceipt: () => void;
  save: () => Promise<void>;
  reset: () => void;
  load: (preserve?: boolean) => Promise<void>;
}
const wrappers: ReturnType<typeof mount>[] = [];
async function mountPage(attachTo?: HTMLElement, warehouseDirect = false) {
  const wrapper = mount(MetalInternalReceiptView, {
    props: { warehouseDirect },
    attachTo,
    global: {
      plugins: [ElementPlus],
      stubs: {
        AppWindowDialog: {
          props: ['modelValue', 'title'],
          template: '<div v-if="modelValue" :aria-label="title"><slot /><slot name="footer" /></div>'
        }
      }
    }
  });
  wrappers.push(wrapper);
  await flushPromises();
  return { wrapper, vm: wrapper.vm as unknown as ViewModel };
}

beforeEach(() => {
  vi.resetAllMocks();
  sessionStorage.clear();
  access.allowed = true;
  route.query = { schedule_product_id: 'plan-1', plan_category: 'METAL' };
  Object.assign(identity, {
    user: { id: 7, is_superuser: false },
    initialized: true,
    identityReady: true,
    identityGeneration: 0,
    identityRequestGeneration: 0
  });
  vi.mocked(api.fetchMetalReceiptPreview).mockResolvedValue(structuredClone(preview));
  vi.mocked(api.confirmInternalReceipt).mockResolvedValue(structuredClone(result));
  vi.mocked(api.findInternalReceipt).mockRejectedValue(httpError(404));
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
});

describe('金工半成品入库', () => {
  it('仓库按整单直接入库沿用数量依据和确认框，唯一库区自动带入，断网通过直接入库编号回查', async () => {
    route.query = { production_task_id: 'task-1', plan_category: 'METAL' };
    const { schedule_product_id: _planId, ...base } = structuredClone(preview);
    vi.mocked(api.fetchMetalReceiptPreview).mockResolvedValue({
      ...base,
      production_task_id: 'task-1',
      zones: [base.zones[0]!]
    });
    vi.mocked(api.confirmInternalReceipt).mockRejectedValueOnce(new Error('断网'));
    vi.mocked(api.findInternalReceipt).mockResolvedValue({ ...result, status: 'CONFIRMED' });
    const { wrapper } = await mountPage(undefined, true);
    expect(api.fetchMetalReceiptPreview).toHaveBeenCalledWith({ production_task_id: 'task-1' }, true);
    expect(wrapper.get('h1').text()).toBe('金工直接入库');
    await wrapper.get('input[aria-label="前腿管本次入库"]').setValue('20');
    await wrapper.get('.footer-actions .el-button--primary').trigger('click');
    const dialog = wrapper.get('[aria-label="确认金工入库"]');
    expect(dialog.text()).toContain('半成品仓 / A区');
    await dialog.get('.el-button--primary').trigger('click');
    await flushPromises();
    expect(api.confirmInternalReceipt).toHaveBeenCalledExactlyOnceWith(
      expect.objectContaining({
        production_task_id: 'task-1',
        plan_category: 'METAL',
        zone_id: 'zone-1',
        lines: [{ bom_line_id: 'front', quantity: '20' }]
      }),
      '"revision-1"',
      true
    );
    expect(api.findInternalReceipt).toHaveBeenCalledWith(
      vi.mocked(api.confirmInternalReceipt).mock.calls[0]![0].request_id,
      true
    );
    expect(sessionStorage.length).toBe(0);
  });
  it.each([
    ['张', '', '单耗 支/张'],
    ['', '2', '单耗']
  ])('整单隐藏原料颜色，单位为“%s”且单耗为“%s”时不推测单耗', async (unit, usage, heading) => {
    route.query = { production_task_id: 'task-1', plan_category: 'METAL' };
    const { schedule_product_id: _planId, ...base } = structuredClone(preview);
    vi.mocked(api.fetchMetalReceiptPreview).mockResolvedValue({
      ...base,
      production_task_id: 'task-1',
      product_unit: unit,
      product_color: '',
      order_quantity_display: unit ? '2,000 张' : '100 张 / 20 套',
      lines: [{ ...line, usage, attributes: { ...line.attributes, color: '' } }]
    });
    const { wrapper, vm } = await mountPage();
    const headers = wrapper.findAll('.d1-lines th').map(cell => cell.text());
    expect(headers).not.toContain('原料颜色');
    expect(headers).toContain(heading);
    expect(wrapper.findAll('.d1-lines tbody td')[headers.indexOf(heading)]!.text()).toBe('—');
    expect(wrapper.get('.d1-lines th input[aria-label="订单套数"]').attributes('disabled')).toBeDefined();
    vm.rows[0]!.quantity = '3';
    vm.confirmReceipt();
    await flushPromises();
    expect(wrapper.get('.d1-confirm-lines').text()).not.toContain('原料颜色');
  });
  it('整单管材按单耗带出本次支数，缺单耗或报工依据不齐的行不代填，超额允许修正后确认', async () => {
    route.query = { production_task_id: 'task-1', plan_category: 'METAL' };
    const { schedule_product_id: _planId, ...data } = structuredClone(preview);
    data.lines[1]!.usage = '';
    data.lines[2]!.metal_processing.basis_ready = false;
    vi.mocked(api.fetchMetalReceiptPreview).mockResolvedValue({ ...data, production_task_id: 'task-1' });
    const { wrapper, vm } = await mountPage(document.body);
    const sets = wrapper.get<HTMLInputElement>('.d1-lines th:last-child input[aria-label="订单套数"]');
    expect(document.activeElement).toBe(sets.element);
    await sets.setValue('50');
    expect(vm.rows.map(row => row.quantity)).toEqual(['100', '', '']);
    expect(wrapper.find('.d1-lines tbody [role="alert"]').exists()).toBe(false);
    expect(wrapper.get('input[aria-label="前腿管本次入库"]').attributes('aria-invalid')).toBe('true');
    await wrapper.get('.d1-lines tbody .el-input').trigger('mouseenter');
    await vi.waitFor(() =>
      expect(document.querySelector('.receipt-quantity-tip [role=alert]')?.textContent).toBe('最多 80 支')
    );
    expect(wrapper.get('.footer-actions .el-button--primary').attributes('disabled')).toBeDefined();
    await wrapper.get('input[aria-label="前腿管本次入库"]').setValue('80');
    await wrapper.get('input[aria-label="后腿管本次入库"]').setValue('20');
    await wrapper.get('.footer-actions .el-button--primary').trigger('click');
    expect(vm.dialog).toBe('confirm');
    expect(wrapper.find('.d1-confirm-lines th input').exists()).toBe(false);
    await vm.save();
    expect(api.confirmInternalReceipt).toHaveBeenCalledWith(
      expect.objectContaining({
        production_task_id: 'task-1',
        lines: [
          { bom_line_id: 'front', quantity: '80' },
          { bom_line_id: 'rear', quantity: '20' }
        ]
      }),
      '"revision-1"'
    );
    expect(wrapper.get<HTMLInputElement>('.d1-lines th input').element.value).toBe('');
  });
  it('多色按整单读取并提交一次，超时后从原任务恢复原请求', async () => {
    route.query = { production_task_id: 'task-1', plan_category: 'METAL' };
    const { schedule_product_id: _planId, ...base } = structuredClone(preview);
    const merged: MetalReceiptPreview = {
      ...base,
      production_task_id: 'task-1',
      product_color: '',
      product: '双人扶手椅',
      order_quantity_display: '2,000 张',
      lines: [line]
    };
    vi.mocked(api.fetchMetalReceiptPreview).mockResolvedValue(merged);
    const { wrapper, vm } = await mountPage();
    expect(api.fetchMetalReceiptPreview).toHaveBeenCalledWith({ production_task_id: 'task-1' });
    expect(wrapper.get('.d1-context').text()).toContain('2,000 张');
    expect(wrapper.findAll('[aria-label="前腿管本次入库"]')).toHaveLength(1);
    vm.rows[0]!.quantity = '65';
    vi.mocked(api.confirmInternalReceipt).mockRejectedValueOnce(new AxiosError('超时', 'ECONNABORTED'));
    await vm.save();
    const [original, version] = vi.mocked(api.confirmInternalReceipt).mock.calls[0]!;
    expect(original).toMatchObject({
      plan_category: 'METAL',
      production_task_id: 'task-1',
      lines: [{ bom_line_id: 'front', quantity: '65' }]
    });
    expect(original).not.toHaveProperty('schedule_product_id');
    expect(version).toBe(merged.etag);
    const taskKey = 'internal-receipt-pending:task:task-1:METAL:user:7';
    expect(sessionStorage.getItem(taskKey)).toBeTruthy();
    expect(sessionStorage.getItem(pendingKey)).toBeNull();
    const resumed = await mountPage();
    expect(api.findInternalReceipt).toHaveBeenLastCalledWith(original.request_id);
    expect(api.confirmInternalReceipt).toHaveBeenCalledTimes(1);
    await resumed.vm.save();
    expect(api.confirmInternalReceipt).toHaveBeenLastCalledWith(original, version);
    expect(sessionStorage.getItem(taskKey)).toBeNull();
  });

  it('整单入口拒绝单款或其他任务的预览', async () => {
    route.query = { production_task_id: 'task-1', plan_category: 'METAL' };
    const { vm } = await mountPage();
    expect(vm.error).toContain('当前金工计划');
    expect(vm.rows).toHaveLength(0);
    expect(api.confirmInternalReceipt).not.toHaveBeenCalled();
  });
  it.each(['', '{broken', '{"payload":{"request_id":"historical-uuid","lines":[{"quantity":2}]},"etag":"old"}'])(
    '无主legacy原文隔离，不恢复、不回查、不允许新UUID绕过 %j',
    async raw => {
      const key = 'internal-receipt-pending:plan-1:METAL';
      sessionStorage.setItem(key, raw);
      const { vm, wrapper } = await mountPage();
      await vm.save();
      expect(wrapper.text()).toContain('管理员人工核对');
      expect(api.fetchMetalReceiptPreview).not.toHaveBeenCalled();
      expect(api.findInternalReceipt).not.toHaveBeenCalled();
      expect(api.confirmInternalReceipt).not.toHaveBeenCalled();
      expect(sessionStorage.getItem(key)).toBe(raw);
      expect(sessionStorage.getItem(pendingKey)).toBeNull();
    }
  );
  it('Axios取消只保留原pending，不启动恢复GET或再次POST', async () => {
    const { vm } = await mountPage();
    vm.rows[0]!.quantity = '2';
    vi.mocked(api.confirmInternalReceipt).mockRejectedValueOnce(new CanceledError('identity boundary'));
    await vm.save();
    expect(api.findInternalReceipt).not.toHaveBeenCalled();
    expect(api.confirmInternalReceipt).toHaveBeenCalledTimes(1);
    expect(sessionStorage.getItem(pendingKey)).not.toBeNull();
  });
  it('A请求晚失败不能在B身份下启动恢复GET，A pending逐字保留', async () => {
    const { vm } = await mountPage();
    vm.rows[0]!.quantity = '2';
    let reject!: (cause: Error) => void;
    vi.mocked(api.confirmInternalReceipt).mockReturnValueOnce(
      new Promise((_, fail) => {
        reject = fail;
      })
    );
    const operation = vm.save();
    await flushPromises();
    const raw = sessionStorage.getItem(pendingKey);
    identity.user = { id: 8, is_superuser: false };
    identity.identityGeneration += 1;
    identity.identityRequestGeneration += 1;
    reject(new AxiosError('late network failure'));
    await operation;
    expect(api.findInternalReceipt).not.toHaveBeenCalled();
    expect(sessionStorage.getItem(pendingKey)).toBe(raw);
    expect(sessionStorage.getItem('internal-receipt-pending:plan-1:METAL:user:8')).toBeNull();
  });
  it('恢复GET迟到404也不能在新身份下按旧payload重试POST', async () => {
    const payload = {
      request_id: 'original-id',
      schedule_product_id: 'plan-1',
      plan_category: 'METAL',
      zone_id: 'zone-1',
      receipt_date: '2026-09-29',
      remark: '',
      lines: [{ bom_line_id: 'front', quantity: 2 }]
    };
    const raw = JSON.stringify({ etag: 'original-etag', payload });
    sessionStorage.setItem(pendingKey, raw);
    let reject!: (cause: Error) => void;
    vi.mocked(api.findInternalReceipt).mockReturnValueOnce(
      new Promise((_, fail) => {
        reject = fail;
      })
    );
    await mountPage();
    identity.user = { id: 8, is_superuser: false };
    identity.identityGeneration += 1;
    identity.identityRequestGeneration += 1;
    reject(httpError(404));
    await flushPromises();
    expect(api.confirmInternalReceipt).not.toHaveBeenCalled();
    expect(sessionStorage.getItem(pendingKey)).toBe(raw);
  });
  it('15列无勾选，先确认正数行，空白和0不提交', async () => {
    const { wrapper, vm } = await mountPage();
    expect(wrapper.findAll('.d1-lines th')).toHaveLength(15);
    expect(wrapper.get('.d1-lines').text()).toContain('原料颜色');
    expect(wrapper.get('.d1-lines').text()).toContain('单耗 支/把');
    expect(wrapper.find('input[type="checkbox"]').exists()).toBe(false);
    vm.confirmReceipt();
    expect(vm.dialog).toBe('');
    vm.rows[0]!.quantity = '0';
    vm.confirmReceipt();
    expect(vm.dialog).toBe('');
    vm.rows[2]!.quantity = '20';
    vm.confirmReceipt();
    expect(vm.dialog).toBe('confirm');
    expect(api.confirmInternalReceipt).not.toHaveBeenCalled();
    await vm.save();
    expect(api.confirmInternalReceipt).toHaveBeenCalledWith(
      expect.objectContaining({ lines: [{ bom_line_id: 'arm', quantity: '20' }], plan_category: 'METAL' }),
      '"revision-1"'
    );
    expect(ElMessage.success).toHaveBeenCalledWith(
      expect.objectContaining({ message: expect.stringContaining('RK-real-response') })
    );
    expect(vm.rows.every(row => row.quantity === '')).toBe(true);
  });

  it.each(['-1', '1.5', '1e2', 'NaN', 'Infinity', '9007199254740992', '一百'])(
    '阻止非法支数 %s，校验只出气泡',
    async value => {
      const { vm } = await mountPage();
      vm.rows[0]!.quantity = value;
      vm.confirmReceipt();
      expect(vm.dialog).toBe('');
      expect(vm.error).toBe('');
      expect(ElMessage.warning).toHaveBeenCalledWith(
        expect.objectContaining({ message: expect.stringContaining('整数支数') })
      );
      expect(api.confirmInternalReceipt).not.toHaveBeenCalled();
    }
  );

  it('使用后端包含未来约束的额度，不根据当前报工放大上限', async () => {
    const limited = structuredClone(preview);
    limited.lines[0]!.metal_processing.can_receive = '20';
    limited.lines[0]!.metal_processing.future_blockers = ['后续方案仅支持本次20支'];
    vi.mocked(api.fetchMetalReceiptPreview).mockResolvedValue(limited);
    const { vm } = await mountPage();
    vm.rows[0]!.quantity = '21';
    vm.confirmReceipt();
    expect(vm.dialog).toBe('');
    expect(ElMessage.warning).toHaveBeenCalledWith(
      expect.objectContaining({ message: expect.stringContaining('最多可入 20 支') })
    );
    vm.rows[0]!.quantity = '20';
    vm.confirmReceipt();
    expect(vm.dialog).toBe('confirm');
  });

  it('真实报工0和依据缺失分别展示，禁用输入不显示支后缀', async () => {
    const mixed = structuredClone(preview);
    mixed.lines[1]!.metal_processing = {
      ...mixed.lines[1]!.metal_processing,
      basis_ready: false,
      blockers: ['没有已批准方案'],
      reported_minimum: null,
      first_output_limit: null,
      can_receive: '0'
    };
    mixed.lines[2]!.metal_processing = { ...mixed.lines[2]!.metal_processing, reported_minimum: '0', can_receive: '0' };
    vi.mocked(api.fetchMetalReceiptPreview).mockResolvedValue(mixed);
    const { wrapper } = await mountPage();
    const missing = wrapper.get('[aria-label="后腿管本次入库"]');
    expect(missing.attributes('disabled')).toBeDefined();
    expect(missing.attributes('placeholder')).toBe('依据不完整');
    expect(wrapper.get('[aria-label="后腿管最低报工"]').text()).toBe('— 查看原因');
    expect(wrapper.get('[aria-label="扶手管最低报工"]').text()).toBe('0');
    expect(wrapper.findAll('.d1-lines .d1-unit')).toHaveLength(1);
    await wrapper.get('[aria-label="后腿管最低报工"]').trigger('click');
    expect(wrapper.find('.d1-basis').text()).toContain('没有已批准方案');
  });

  it('重填只清数量，保留备注', async () => {
    const { wrapper, vm } = await mountPage();
    expect(wrapper.find('.d1-workspace h2').exists()).toBe(false);
    expect(wrapper.get('.d1-fields .d1-refresh').text()).toBe('刷新');
    const remark = wrapper.get('.footer-bar textarea[aria-label="入库备注"]');
    expect(remark.attributes('rows')).toBe('2');
    vm.rows[0]!.quantity = '20';
    await remark.setValue('放一楼右侧');
    vm.reset();
    expect(vm.rows[0]!.quantity).toBe('');
    expect(vm.remark).toBe('放一楼右侧');
  });

  it('金工申请没有库区也可从确认弹窗提交，由仓库分配', async () => {
    vi.mocked(api.fetchMetalReceiptPreview).mockResolvedValue({ ...structuredClone(preview), zones: [] });
    const { wrapper } = await mountPage();
    expect(wrapper.find('[aria-label="库区"]').exists()).toBe(false);
    await wrapper.get('input[aria-label="前腿管本次入库"]').setValue('20');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '提交待入库')!
      .trigger('click');
    const dialog = wrapper.get('[aria-label="确认提交半成品入库申请"]');
    expect(dialog.text()).toContain('仓库分配库区并确认后');
    await dialog
      .findAll('button')
      .find(button => button.text() === '提交申请')!
      .trigger('click');
    await flushPromises();
    const submit = vi.mocked(api.confirmInternalReceipt);
    expect(submit).toHaveBeenCalledTimes(1);
    expect(submit.mock.calls[0]![0]).toMatchObject({
      plan_category: 'METAL',
      lines: [{ bom_line_id: 'front', quantity: '20' }]
    });
    expect(submit.mock.calls[0]![0]).not.toHaveProperty('zone_id');
  });

  it('服务端400只显示气泡，保留输入且清除待核对记录', async () => {
    const { wrapper, vm } = await mountPage();
    vm.rows[0]!.quantity = '20';
    vi.mocked(api.confirmInternalReceipt).mockRejectedValueOnce(httpError(400));
    await vm.save();
    await flushPromises();
    expect(vm.error).toBe('');
    expect(wrapper.findComponent({ name: 'ElAlert' }).exists()).toBe(false);
    expect(ElMessage.warning).toHaveBeenCalledWith(expect.objectContaining({ message: '状态 400' }));
    expect(vm.rows[0]!.quantity).toBe('20');
    expect(vm.pending).toBeNull();
    expect(sessionStorage.getItem(pendingKey)).toBeNull();
  });

  it('412刷新真实额度，保留填写，超出新额度不能再次提交', async () => {
    const { vm } = await mountPage();
    vm.rows[0]!.quantity = '20';
    vm.remark = '保留说明';
    vi.mocked(api.confirmInternalReceipt).mockRejectedValueOnce(httpError(412));
    const changed = structuredClone(preview);
    changed.etag = '"revision-2"';
    changed.lines[0]!.metal_processing.can_receive = '10';
    vi.mocked(api.fetchMetalReceiptPreview).mockResolvedValue(changed);
    await vm.save();
    const first = vi.mocked(api.confirmInternalReceipt).mock.calls[0]![0];
    expect(vm.pending).toBeNull();
    expect(vm.error).toBe('');
    expect(vm.rows[0]!.quantity).toBe('20');
    expect(vm.remark).toBe('保留说明');
    vm.confirmReceipt();
    expect(vm.dialog).toBe('');
    expect(api.confirmInternalReceipt).toHaveBeenCalledTimes(1);
    vm.rows[0]!.quantity = '10';
    await vm.save();
    const next = vi.mocked(api.confirmInternalReceipt).mock.calls[1]!;
    expect(next[0].request_id).not.toBe(first.request_id);
    expect(next[1]).toBe('"revision-2"');
  });

  it('旧预览响应不会覆盖较新额度', async () => {
    const { vm } = await mountPage();
    let finish!: (data: MetalReceiptPreview) => void;
    vi.mocked(api.fetchMetalReceiptPreview)
      .mockReturnValueOnce(
        new Promise(resolve => {
          finish = resolve;
        })
      )
      .mockResolvedValueOnce({ ...preview, etag: 'latest' });
    const old = vm.load();
    await vm.load();
    finish(preview);
    await old;
    expect(vm.preview?.etag).toBe('latest');
  });

  it('超时回查成功不再POST，仅按真实入库结果清理原请求', async () => {
    const { vm } = await mountPage();
    vm.rows[0]!.quantity = '20';
    vi.mocked(api.confirmInternalReceipt).mockRejectedValueOnce(new AxiosError('超时', 'ECONNABORTED'));
    vi.mocked(api.findInternalReceipt).mockResolvedValue(result);
    await vm.save();
    expect(api.confirmInternalReceipt).toHaveBeenCalledTimes(1);
    expect(api.findInternalReceipt).toHaveBeenCalledTimes(1);
    expect(vm.pending).toBeNull();
    expect(sessionStorage.getItem(pendingKey)).toBeNull();
  });

  it('超时回查404保留原请求，用户核对时只用原payload和etag重试', async () => {
    const { vm } = await mountPage();
    vm.rows[0]!.quantity = '20';
    vm.remark = '原说明';
    vi.mocked(api.confirmInternalReceipt).mockRejectedValueOnce(new AxiosError('超时', 'ECONNABORTED'));
    await vm.save();
    const original = JSON.parse(JSON.stringify(vi.mocked(api.confirmInternalReceipt).mock.calls[0])) as [
      ReceiptPayload,
      string
    ];
    expect(vm.pending?.payload.request_id).toBe(original[0].request_id);
    expect(sessionStorage.getItem(pendingKey)).not.toBeNull();
    vm.rows[0]!.quantity = '60';
    vm.remark = '不可覆盖原请求';
    await vm.save();
    expect(vi.mocked(api.confirmInternalReceipt).mock.calls[1]).toEqual(original);
    expect(vm.pending).toBeNull();
  });

  it('恢复旧金工页记录，保留原日期备注库区且启动仅回查', async () => {
    const payload: ReceiptPayload = {
      request_id: 'original-request',
      schedule_product_id: 'plan-1',
      plan_category: 'METAL',
      zone_id: 'zone-2',
      receipt_date: '2026-09-28',
      remark: '旧备注',
      lines: [{ bom_line_id: 'front', quantity: '20' }]
    };
    sessionStorage.setItem(pendingKey, JSON.stringify({ payload, etag: 'original-etag' }));
    const { vm } = await mountPage();
    expect(vm.pending?.payload).toEqual(payload);
    expect(vm.remark).toBe('旧备注');
    expect(vm.rows[0]!.quantity).toBe('20');
    expect(api.findInternalReceipt).toHaveBeenCalledWith('original-request');
    expect(api.confirmInternalReceipt).not.toHaveBeenCalled();
  });

  it('兼容旧页数字型数量，保留原payload并回查已成功请求', async () => {
    const payload: MetalReceiptPayload = {
      request_id: 'old-number-request',
      schedule_product_id: 'plan-1',
      plan_category: 'METAL',
      zone_id: 'zone-1',
      receipt_date: '2026-09-28',
      remark: '',
      lines: [{ bom_line_id: 'front', quantity: 20 }]
    };
    sessionStorage.setItem(pendingKey, JSON.stringify({ payload, etag: 'old-etag' }));
    const { vm } = await mountPage();
    expect(vm.error).not.toContain('无法读取');
    expect(vm.pending?.payload).toEqual(payload);
    expect(vm.rows[0]!.quantity).toBe('20');
    expect(api.confirmInternalReceipt).not.toHaveBeenCalled();
    vi.mocked(api.findInternalReceipt).mockResolvedValue(result);
    await vm.save();
    expect(api.confirmInternalReceipt).not.toHaveBeenCalled();
    expect(sessionStorage.getItem(pendingKey)).toBeNull();
  });

  it.each([400, 403, 404])('恢复时先回查404，再收到POST %s仍保留原请求，不当作确定未保存', async status => {
    const { vm } = await mountPage();
    vm.rows[0]!.quantity = '20';
    vi.mocked(api.confirmInternalReceipt).mockRejectedValueOnce(new AxiosError('超时', 'ECONNABORTED'));
    await vm.save();
    const original = sessionStorage.getItem(pendingKey);
    vi.mocked(api.confirmInternalReceipt).mockRejectedValueOnce(httpError(status));
    await vm.save();
    expect(sessionStorage.getItem(pendingKey)).toBe(original);
    expect(vm.pending).not.toBeNull();
    expect(vm.error).toContain('原提交结果仍待核对');
    expect(vi.mocked(api.confirmInternalReceipt).mock.calls[1]).toEqual(
      vi.mocked(api.confirmInternalReceipt).mock.calls[0]
    );
  });

  it('409同请求内容冲突保留原编号，不把不同内容的回查结果当作本次成功', async () => {
    const { vm } = await mountPage();
    vm.rows[0]!.quantity = '20';
    vi.mocked(api.confirmInternalReceipt).mockRejectedValueOnce(httpError(409));
    vi.mocked(api.findInternalReceipt).mockResolvedValue(result);
    await vm.save();
    expect(vm.pending).not.toBeNull();
    expect(sessionStorage.getItem(pendingKey)).not.toBeNull();
    expect(api.findInternalReceipt).not.toHaveBeenCalled();
    expect(ElMessage.success).not.toHaveBeenCalled();
    expect(vm.error).toContain('保存内容与本次内容不一致');
    await vm.save();
    expect(api.findInternalReceipt).not.toHaveBeenCalled();
    expect(api.confirmInternalReceipt).toHaveBeenCalledTimes(1);
    const restored = await mountPage();
    expect(restored.vm.error).toContain('保存内容与本次内容不一致');
    expect(api.findInternalReceipt).not.toHaveBeenCalled();
    expect(ElMessage.success).not.toHaveBeenCalled();
  });

  it('原请求已删除时结束核对并解锁，用户再次确认才使用新编号提交', async () => {
    const { wrapper, vm } = await mountPage();
    vm.rows[0]!.quantity = '20';
    vi.mocked(api.confirmInternalReceipt).mockRejectedValueOnce(new AxiosError('响应丢失', 'ECONNABORTED'));
    await vm.save();
    const original = vi.mocked(api.confirmInternalReceipt).mock.calls[0]!;
    const message = '本次待入库记录已删除，不能重复提交；如需重新入库，请重新填写。';
    vi.mocked(api.confirmInternalReceipt).mockRejectedValueOnce(
      Object.assign(new AxiosError(message), {
        response: { status: 409, data: { error: { code: 'RECEIPT_REQUEST_DELETED', message } } }
      })
    );

    await vm.save();
    await flushPromises();

    expect(vi.mocked(api.confirmInternalReceipt).mock.calls[1]).toEqual(original);
    expect(api.confirmInternalReceipt).toHaveBeenCalledTimes(2);
    expect(vm.pending).toBeNull();
    expect(sessionStorage.getItem(pendingKey)).toBeNull();
    expect(ElMessage.warning).toHaveBeenCalledWith(expect.objectContaining({ message }));
    expect(ElMessage.success).not.toHaveBeenCalled();
    expect(wrapper.get('input[aria-label="前腿管本次入库"]').attributes('disabled')).toBeUndefined();
    expect(wrapper.text()).not.toContain('核对本次提交');

    await wrapper.get('input[aria-label="前腿管本次入库"]').setValue('10');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '提交待入库')!
      .trigger('click');
    expect(vm.dialog).toBe('confirm');
    expect(api.confirmInternalReceipt).toHaveBeenCalledTimes(2);
    await vm.save();
    const next = vi.mocked(api.confirmInternalReceipt).mock.calls[2]![0];
    expect(next.request_id).not.toBe(original[0].request_id);
    expect(next.lines).toEqual([{ bom_line_id: 'front', quantity: '10' }]);
  });

  it('损坏的原请求不删除、不覆盖，也不发起新入库', async () => {
    sessionStorage.setItem(pendingKey, '{broken');
    const { vm } = await mountPage();
    await vm.save();
    expect(vm.error).toContain('待核对请求记录无法读取');
    expect(sessionStorage.getItem(pendingKey)).toBe('{broken');
    expect(api.confirmInternalReceipt).not.toHaveBeenCalled();
  });

  it('缺少新版契约时明确阻断，不使用旧额度代替加工依据', async () => {
    const legacy = { ...preview, metal_processing: undefined } as unknown as MetalReceiptPreview;
    vi.mocked(api.fetchMetalReceiptPreview).mockResolvedValue(legacy);
    const { vm } = await mountPage();
    await vm.save();
    expect(vm.error).toContain('尚未启用新版金工入库');
    expect(vm.preview).toBeNull();
    expect(api.confirmInternalReceipt).not.toHaveBeenCalled();
  });

  it('整体未来方案阻断时不能确认入库，无权限时不加载资料', async () => {
    const future = structuredClone(preview);
    future.metal_processing.future_blockers = ['后续方案不能覆盖本次入库'];
    vi.mocked(api.fetchMetalReceiptPreview).mockResolvedValue(future);
    const { vm } = await mountPage();
    vm.rows[0]!.quantity = '20';
    vm.confirmReceipt();
    expect(vm.dialog).toBe('');
    expect(api.confirmInternalReceipt).not.toHaveBeenCalled();
    vi.mocked(api.fetchMetalReceiptPreview).mockClear();
    access.allowed = false;
    const denied = await mountPage();
    expect(denied.wrapper.text()).toContain('没有半成品入库权限');
    expect(api.fetchMetalReceiptPreview).not.toHaveBeenCalled();
  });
});
