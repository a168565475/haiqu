import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { sayGuide } from '@/test/guide';
import { carton, detail, metalPipe, product, semi } from '../issue-form/spec-fixtures';
import type { useIssueDetail } from './use-issue-detail';
import IssueDetail from './index.vue';

const navigation = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }));
const api = vi.hoisted(() => ({ detail: vi.fn(), preview: vi.fn(), confirm: vi.fn(), returned: vi.fn() }));
const access = vi.hoisted(() => ({ superuser: true, scope: 'MODULE', permissions: [] as string[] }));
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { issueId: 'issue-1' }, query: {} }),
  useRouter: () => navigation
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: {
      id: 1,
      is_superuser: access.superuser,
      effective_access: {
        legacy_sources: [],
        actions: Object.fromEntries(access.permissions.map(code => [code, { scopes: [access.scope], sources: [] }]))
      }
    },
    canReadAccessDirectory: false,
    hasPermission: (code: string) => access.superuser || access.permissions.includes(code)
  })
}));
vi.mock('@/api/materialIssues', () => ({
  materialIssueProductImageUrl: (taskId: string, fileId: string) => `/product-images/${taskId}/${fileId}/`,
  fetchMaterialIssue: api.detail,
  previewMaterialIssue: api.preview,
  confirmMaterialIssue: api.confirm,
  returnMaterialIssue: api.returned
}));

const wrappers: VueWrapper[] = [];
const dialogStub = {
  props: { modelValue: Boolean, title: String },
  template: '<section><slot/><slot name="footer"/></section>'
};

async function detailView(value: object = detail()) {
  api.detail.mockResolvedValue({ data: value, etag: '"issue-1"' });
  const wrapper = mount(IssueDetail, {
    global: { plugins: [ElementPlus], stubs: { AppWindowDialog: dialogStub, ProductImage: true } }
  });
  wrappers.push(wrapper);
  await flushPromises();
  return wrapper;
}

/** 页面内部状态，用来直接触发预检和检查传给确认窗口的明细 */
const detailState = (view: VueWrapper) =>
  view.vm as unknown as {
    [Key in keyof DetailState]: DetailState[Key] extends { value: infer Value } ? Value : DetailState[Key];
  };
type DetailState = ReturnType<typeof useIssueDetail>;

const button = (view: VueWrapper, text: string) => view.findAll('button').find(item => item.text() === text)!;
const factText = (view: VueWrapper, label: string) => view.get(`[data-fact="${label}"]`).text();

function tableValue(wrapper: VueWrapper, label: string): string {
  const table = wrapper.findAll('section.detail-table')[1]!;
  const index = table.findAll('thead th').findIndex(cell => cell.text() === label);
  expect(index).toBeGreaterThanOrEqual(0);
  return table.findAll('tbody tr')[0]!.findAll('td')[index]!.text();
}

beforeEach(() => {
  vi.resetAllMocks();
  Object.assign(access, { superuser: true, scope: 'MODULE', permissions: [] });
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
  window.history.replaceState(null, '');
});

describe('教我改领料单', () => {
  it('退回的单写明原因，点修改后接着带着改', async () => {
    window.history.replaceState({ guide: true, purpose: 'fix' }, '');
    const events = [{ id: 'e', action: 'RETURNED', reason: '数量多了', actor: { name: '仓管甲' }, created_at: '' }];
    const view = await detailView({ ...detail(), status: 'RETURNED', audit_events: events });
    await sayGuide('仓库退回的原因：数量多了');
    await view.get('[data-testid="edit-issue"]').trigger('click');
    expect(navigation.push).toHaveBeenCalledWith(
      expect.objectContaining({ name: 'material-issue-edit', state: { guide: true } })
    );
  });

  it('还在仓库手里的，说明要请仓库退回', async () => {
    window.history.replaceState({ guide: true, purpose: 'fix' }, '');
    await detailView({ ...detail(), status: 'PENDING_REVIEW' });
    await sayGuide('车间现在改不了');
  });
});

describe('数量展示、库存提示与出库预检', () => {
  it.each(['PUBLIC_V2', null] as const)('待审%s超过BOM参考但可用库存足够时不报无法出库', async stockMode => {
    const value = detail(stockMode);
    value.status = 'PENDING_REVIEW';
    Object.assign(value.lines[0]!, {
      requested_quantity: '80',
      order_remaining: '0',
      available_stock: '200',
      max_issue_quantity: '100'
    });
    const wrapper = await detailView(value);
    expect(wrapper.find('.error-banner').exists()).toBe(false);
    expect(wrapper.text()).not.toContain('超过订单可领数量');
  });

  it('待审数量未超过物理余额但超过扣占用后的可用库存时提示阻断', async () => {
    const value = detail();
    value.status = 'PENDING_REVIEW';
    Object.assign(value.lines[0]!, { requested_quantity: '80', available_stock: '200', max_issue_quantity: '60' });
    const wrapper = await detailView(value);
    expect(wrapper.get('.error-banner').text()).toContain('扣除其他占用后可领 60');
    expect(wrapper.get('.error-banner').text()).not.toContain('订单可领数量');
  });

  it.each([
    ['TASK_SEWING', true, true, ['辅料领料明细', '裁片领料明细']],
    ['TASK_SEWING', false, true, ['裁片领料明细']],
    ['TASK_SEWING', true, false, ['辅料领料明细']],
    ['TASK_ASSEMBLY', true, true, ['原材料领料明细', '半成品领料明细']]
  ] as const)('%s 详情按原料 %s 和裁片或部位 %s 的实际记录显示分区', async (scope, raw, part, titles) => {
    const value = detail();
    const line = value.lines[0]!;
    value.lines = [];
    Object.assign(value, { issue_scope: scope, status: 'PENDING_REVIEW' });
    if (raw) value.lines.push({ ...line, id: 'raw', line_type: 'RAW', material_name: '包边带' });
    if (part)
      value.lines.push({ ...line, material_name: '管套', color: '藏青', unit: '片', requested_quantity: '1000' });
    value.line_count = value.lines.length;
    const view = await detailView(value);
    expect(view.findAll('.detail-table h2').map(item => item.text())).toEqual(titles);
    expect(view.findAll('.detail-table tbody tr')).toHaveLength(value.line_count);
    if (part) {
      const table = view.findAll('.detail-table').at(-1)!;
      expect(table.text()).toContain('管套');
      expect(table.text()).toContain('藏青');
      expect(table.text()).toContain('1000');
    }
  });

  it('装配领料单只有原材料时隐藏半成品明细', async () => {
    const value = detail();
    value.status = 'ISSUED';
    Object.assign(value.lines[0]!, metalPipe, { requested_quantity: '12', issued_quantity: '12' });
    const wrapper = await detailView(value);
    expect(wrapper.text()).toContain('方管');
    expect(wrapper.text()).not.toContain('外发回库半成品领料');
    expect(wrapper.get('[data-fact="库存处理"]').text()).not.toContain('半成品领用');
  });

  it.each([
    { line: metalPipe, showSemi: false },
    { line: semi, showSemi: true }
  ])('金工详情按实际记录展示 $line.material_name 对应的明细', async ({ line, showSemi }) => {
    const value = detail();
    value.workshop.name = '金工车间';
    value.status = 'ISSUED';
    Object.assign(value.lines[0]!, line, { requested_quantity: '12', issued_quantity: '12' });
    if (line.line_type === 'RAW') {
      Object.assign(value.lines[0]!, {
        public_stock_allocations: [
          {
            id: 'allocation-1',
            balance_id: 'balance-1',
            warehouse_zone: '管材仓 / 一楼',
            requested_quantity: '12',
            stock_quantity: '2',
            stock_unit: '根',
            meter_quantity: '6.10',
            before_quantity: '10',
            after_quantity: '8'
          }
        ]
      });
    }
    const wrapper = await detailView(value);
    expect(
      wrapper
        .findAll('.detail-table h2')
        .map(title => title.text())
        .includes('外发回库半成品领料')
    ).toBe(showSemi);
    expect(wrapper.get('[data-fact="库存处理"]').text().includes('半成品领用')).toBe(showSemi);
    expect(wrapper.text()).toContain(line.material_name);
    if (line.line_type === 'RAW') {
      for (const table of [wrapper.get('.detail-table'), wrapper.get('[data-testid="public-stock-deductions"]')]) {
        const headers = table.findAll('thead th').map(cell => cell.text());
        const cells = table.get('tbody tr').findAll('td');
        expect(cells[headers.indexOf('原管长度')]!.text()).toBe('3.05 m');
        expect(cells[headers.indexOf('切割长度')]!.text()).toBe('500 mm');
      }
    }
  });

  it('仓库审核金工管材时预检按整根显示', async () => {
    const value = detail();
    value.workshop.name = '金工车间';
    value.status = 'PENDING_REVIEW';
    Object.assign(value.lines[0]!, metalPipe, { requested_quantity: '12' });
    api.preview.mockResolvedValue({
      can_confirm: true,
      lines: [
        { line_id: 'line-1', available_stock: '54', order_remaining: '30', max_issue_quantity: '48', bar_count: '2' }
      ]
    });
    const wrapper = await detailView(value);
    await button(wrapper, '审核通过并出库').trigger('click');
    await flushPromises();
    const preview = wrapper.get('[data-testid="issue-live-preview"]');
    const headers = preview.findAll('thead th').map(cell => cell.text());
    const cells = preview.get('tbody tr').findAll('td');
    expect(cells[headers.indexOf('原管长度')]!.text()).toBe('3.05 m');
    expect(cells[headers.indexOf('切割长度')]!.text()).toBe('500 mm');
    expect(preview.text()).toContain('8 根');
    expect(preview.text()).toContain('2 根');
    expect(preview.text()).not.toContain('12 支');
  });

  it('审核详情将材质、规格、颜色单列展示且不显示已完成工艺列', async () => {
    const value = detail();
    value.status = 'PENDING_REVIEW';
    const wrapper = await detailView(value);
    const table = wrapper.findAll('section.detail-table')[1]!;
    const headers = table.findAll('thead th').map(cell => cell.text());
    expect(headers).toContain('材质');
    expect(headers).toContain('规格');
    expect(headers).toContain('颜色');
    expect(headers).not.toContain('已完成工艺 / 库区');
    expect(table.find('tbody tr').text()).toContain('铁');
  });

  it('公共半成品出库后订单剩余与库存快照独立显示', async () => {
    const value = detail();
    value.status = 'ISSUED';
    Object.assign(value.lines[0]!, { issued_quantity: '5', stock_before: '200', stock_after: '195' });
    const wrapper = await detailView(value);
    expect(tableValue(wrapper, '本订单需求')).toBe('100');
    expect(tableValue(wrapper, '本订单剩余')).toBe('70');
    expect(tableValue(wrapper, '本单出库前库存')).toBe('200');
    expect(tableValue(wrapper, '出库后结余')).toBe('195');
  });

  it('公共裁片详情使用冻结行单位提示，旧记录继续保留套说明', async () => {
    const value = detail();
    value.lines[0]!.unit = '件';
    const current = await detailView(value);
    expect(tableValue(current, '单位')).toBe('件');
    expect(current.text()).toContain('半成品按各行单位填写正整数');
    expect(current.text()).not.toContain('裁片按正整数套领取');
    const legacy = await detailView(detail(null));
    expect(legacy.text()).toContain('裁片按正整数套领取');
  });

  it('旧半成品出库记录继续使用历史库存字段，不把库存误称订单需求', async () => {
    const value = detail(null);
    value.status = 'ISSUED';
    Object.assign(value.lines[0]!, { required_quantity: '12', order_remaining: '7', issued_quantity: '5' });
    const wrapper = await detailView(value);
    expect(tableValue(wrapper, '本单出库前库存')).toBe('12');
    expect(tableValue(wrapper, '出库后结余')).toBe('7');
    expect(wrapper.findAll('section.detail-table')[1]!.text()).not.toContain('本订单需求');
    expect(wrapper.get('[data-fact="库存处理"]').text()).not.toContain('从公共库存扣减');
    expect(wrapper.text()).not.toContain('净领数量');
  });

  it('已出库的半成品有退料时，原数量、已退和净领并列显示', async () => {
    const value = detail();
    value.status = 'ISSUED';
    Object.assign(value.lines[0]!, { issued_quantity: '5', returned_quantity: '2', net_issued_quantity: '3' });
    const wrapper = await detailView(value);
    expect(tableValue(wrapper, '实际扣库')).toBe('5');
    expect(tableValue(wrapper, '累计已退')).toBe('2');
    expect(tableValue(wrapper, '净领数量')).toBe('3');
  });

  it('重新核对使用最新公共库存与订单额度，预检不完整阻止确认', async () => {
    const value = detail();
    value.status = 'PENDING_REVIEW';
    api.preview.mockResolvedValueOnce({
      can_confirm: true,
      lines: [{ line_id: 'line-1', available_stock: '9', order_remaining: '6', max_issue_quantity: '6' }]
    });
    const wrapper = await detailView(value);
    const vm = detailState(wrapper);
    await vm.openConfirmation();
    expect(vm.confirmationRows[0]!.available_stock).toBe('9');
    expect(vm.confirmationRows[0]!.order_remaining).toBe('6');
    expect(vm.previewReady).toBe(true);
    api.preview.mockResolvedValueOnce({ can_confirm: true, lines: [] });
    await vm.openConfirmation();
    expect(vm.confirmationRows[0]!.available_stock).toBeUndefined();
    expect(vm.previewReady).toBe(false);
    await vm.confirmIssue();
    expect(api.confirm).not.toHaveBeenCalled();
    expect(vm.previewError).toContain('预检明细不完整');
  });

  it('公共管材确认采用预检根米，明细仅展示实际库区不展示来源UUID', async () => {
    const value = detail();
    value.status = 'PENDING_REVIEW';
    Object.assign(value.lines[0]!, {
      line_type: 'RAW',
      section_code: 'PROFILE',
      requested_quantity: '12',
      bar_count: '99',
      meters: '999.99',
      conversion_snapshot: { kind: 'PIPE', pieces_per_bar: 6, raw_bar_length_m: '3.05' }
    });
    api.preview.mockResolvedValue({
      can_confirm: true,
      lines: [
        {
          line_id: 'line-1',
          available_stock: '60',
          order_remaining: '30',
          max_issue_quantity: '30',
          bar_count: '2',
          meters: '6.10'
        }
      ]
    });
    const wrapper = await detailView(value);
    const vm = detailState(wrapper);
    await vm.openConfirmation();
    expect(vm.confirmationRows[0]!.bar_count).toBe('2');
    expect(vm.confirmationRows[0]!.meters).toBe('6.10');
    expect(wrapper.get('[data-testid="issue-live-preview"]').text()).not.toContain('999.99');
    Object.assign(vm.issue!, { status: 'ISSUED' });
    vm.issue!.lines[0]!.public_stock_allocations = [
      {
        id: 'private-allocation-id',
        balance_id: 'private-source-id',
        warehouse_zone: '管材仓 / 一楼',
        requested_quantity: '12',
        stock_quantity: '2',
        stock_unit: '根',
        meter_quantity: '6.10',
        before_quantity: '10',
        after_quantity: '8',
        before_meter_quantity: null,
        after_meter_quantity: null
      }
    ];
    await flushPromises();
    const deductions = wrapper.get('[data-testid="public-stock-deductions"]');
    expect(deductions.text()).toContain('管材仓 / 一楼');
    expect(deductions.text()).toContain('2 根 / 6.1 米');
    expect(deductions.text()).not.toContain('private-source-id');
    expect(deductions.text()).not.toContain('批次');
  });

  it('装配审核页显示包材的实际规格和待审占用，需求不足时不误报库存不足', async () => {
    const data = detail(null);
    Object.assign(data, { issue_scope: 'TASK_ASSEMBLY', status: 'PENDING_REVIEW' });
    Object.assign(data.lines[0]!, carton, {
      requested_quantity: '5',
      available_stock: '20',
      order_remaining: '3',
      max_issue_quantity: '3'
    });
    const view = await detailView(data);
    expect(view.get('.detail-table').text()).toContain('包材类');
    expect(view.get('.detail-table').text()).toContain('30 × 40');
    expect(view.get('.detail-table').text()).toContain('本订单待审核');
    expect(view.get('.error-banner').text()).toContain('超过包材可领上限');
    expect(view.get('.error-banner').text()).not.toContain('可用库存不足');
    expect(button(view, '审核通过并出库').attributes('disabled')).toBeDefined();
  });
});

describe('本次参考数量', () => {
  it('单款按订单单位显示，装配分管材和车缝，车缝按颜色且辅料与裁片分开', async () => {
    const single = {
      ...detail(),
      product: { ...product, unit: '把' },
      plan_category: 'ASSEMBLY',
      reference_set_count: 400
    };
    expect(factText(await detailView(single), '本次参考数量')).toBe('400 把');
    const assembly = {
      ...detail(),
      issue_scope: 'TASK_ASSEMBLY',
      reference_set_count: 10,
      assembly_set_counts: { pipe: 8, sewing: [{ product_line_id: 'navy', label: '藏青', count: 6 }] }
    };
    expect(factText(await detailView(assembly), '本次参考数量')).toBe('原材料 10、管材 8、车缝藏青 6');
    const sewing = {
      ...detail(),
      issue_scope: 'TASK_SEWING',
      reference_set_count: null,
      sewing_set_counts: [
        { product_line_id: 'navy', label: '藏青', count: 100 },
        { product_line_id: 'grey', label: '深灰', count: 50 }
      ]
    };
    expect(factText(await detailView(sewing), '本次参考数量')).toBe('藏青 100、深灰 50');
    const pieces = {
      ...sewing,
      sewing_set_counts: [{ product_line_id: 'grey', label: '深灰', count: 50 }],
      sewing_piece_set_counts: [{ product_line_id: 'grey', label: '深灰', count: 30 }]
    };
    expect(factText(await detailView(pieces), '本次参考数量')).toBe('辅料深灰 50、裁片深灰 30');
  });
});

describe('旧单据和产品图片', () => {
  it('产品图片使用领料图片接口，不依赖排产查看权限', async () => {
    const view = await detailView({ ...detail(), product: { ...product, image_file_id: 'image-1' } });
    expect(view.getComponent({ name: 'ProductImage' }).props('src')).toBe('/product-images/task-1/image-1/');
  });

  it('旧半成品详情不把历史换算值说成实际原材料扣减', async () => {
    const pipe = { kind: 'PIPE', pieces_per_bar: 6, raw_bar_length_m: '3.05', cutting_length_mm: 500 };
    const allocation = { inbound_line_id: 'inbound-1', inbound_number: '入库-1', zone_name: '原料库', meters: '3.05' };
    const view = await detailView({
      ...detail(null),
      status: 'ISSUED',
      product: null,
      production_task: null,
      workshop: null,
      recipient: null,
      lines: [
        {
          ...semi,
          id: 'raw-line',
          line_type: 'RAW',
          stock_mode: undefined,
          unit: '支',
          requested_quantity: '6',
          issued_quantity: '6',
          bar_count: '1',
          meters: '3.05',
          conversion_snapshot: pipe,
          batch_allocations: [allocation]
        },
        {
          ...semi,
          id: 'semi-line',
          stock_mode: undefined,
          unit: '支',
          requested_quantity: '5',
          issued_quantity: '5',
          order_remaining: '7',
          conversion_snapshot: { kind: 'SEMI_PIPE', pieces_per_bar: 6, issued_bar_count: '99', issued_meters: '999.99' }
        }
      ]
    });
    const [raw, parts] = view.findAll('section.detail-table').map(table => table.text());
    expect(raw).toContain('6 支 → 1 根');
    expect(raw).not.toContain('3.05 米');
    expect(raw).not.toContain('入库-1');
    expect(raw).not.toContain('批次');
    expect(parts).toContain('不扣原材料根数和米数');
    expect(parts).not.toContain('扣根米');
    expect(parts).not.toContain('999.99');
    expect(parts).toContain('出库后结余');
  });
});

describe('出库确认、退回和修改', () => {
  const pending = () => ({ ...detail(), status: 'PENDING_REVIEW' });

  it('预检通过后确认出库，带版本号和请求编号，处理中不重复提交', async () => {
    api.preview.mockResolvedValue({ can_confirm: true, lines: [{ line_id: 'line-1' }] });
    const view = await detailView(pending());
    await button(view, '审核通过并出库').trigger('click');
    await flushPromises();
    api.confirm.mockResolvedValue({ data: { ...detail(), status: 'ISSUED' }, etag: '"issue-2"' });
    const confirm = button(view, '确认出库');
    await Promise.all([confirm.trigger('click'), confirm.trigger('click')]);
    await flushPromises();
    expect(api.confirm).toHaveBeenCalledExactlyOnceWith('issue-1', expect.any(String), '"issue-1"');
    expect(view.find('[data-testid="issue-metal-processing-entry"]').exists()).toBe(false);
    expect(view.text()).toContain('审核记录');
  });

  it('退回原因少于 2 个字不提交，退回带版本号', async () => {
    const view = await detailView(pending());
    const reason = view.get('textarea[aria-label="退回原因"]');
    await reason.setValue(' 错 ');
    await button(view, '确认退回').trigger('click');
    expect(api.returned).not.toHaveBeenCalled();
    api.returned.mockResolvedValue({
      data: {
        ...detail(),
        status: 'RETURNED',
        audit_events: [
          { id: 'e1', action: 'RETURNED', action_display: '退回', actor: { name: '仓管' }, reason: '数量不对' }
        ]
      },
      etag: '"issue-2"'
    });
    await reason.setValue(' 数量不对 ');
    await button(view, '确认退回').trigger('click');
    await flushPromises();
    expect(api.returned).toHaveBeenCalledExactlyOnceWith('issue-1', '数量不对', '"issue-1"');
    expect(view.get('.return-banner').text()).toContain('退回原因：数量不对');
    await button(view, '修改领料单').trigger('click');
    expect(navigation.push).toHaveBeenCalledWith({ name: 'material-issue-edit', params: { issueId: 'issue-1' } });
  });

  it('合并领料的分单只能看，可以打开整单', async () => {
    const view = await detailView({ ...pending(), assembly_root_id: 'root-1' });
    expect(button(view, '审核通过并出库')).toBeUndefined();
    await button(view, '查看整单领料记录').trigger('click');
    expect(navigation.push).toHaveBeenCalledWith({ name: 'material-issue-detail', params: { issueId: 'root-1' } });
  });
});

describe('关联详情的返回范围', () => {
  const issued = () => ({
    ...detail(),
    status: 'ISSUED',
    workshop: { id: 'metal', name: '金工车间' },
    lines: [{ ...metalPipe, id: 'line-1', requested_quantity: '12', issued_quantity: '12' }]
  });
  beforeEach(() => {
    Object.assign(access, {
      superuser: false,
      scope: 'FOLLOWED',
      permissions: [
        'material_issues.view_materialissue',
        'material_issues.view_metalprocessingsource',
        'production_tasks.view_productiontask'
      ]
    });
  });

  it('跟单可看关联明细，返回任务且不提供独立金工来源入口', async () => {
    const view = await detailView(issued());
    expect(api.detail).toHaveBeenCalledWith('issue-1');
    expect(view.text()).toContain('领料-001');
    expect(view.find('[data-testid="issue-metal-processing-entry"]').exists()).toBe(false);
    await button(view, '返回生产任务').trigger('click');
    expect(navigation.push).toHaveBeenCalledWith({ name: 'production-task-detail', params: { taskId: 'task-1' } });
  });

  it('独立模块授权保留返回列表和金工来源入口', async () => {
    access.scope = 'MODULE';
    const view = await detailView(issued());
    await button(view, '返回列表').trigger('click');
    expect(navigation.push).toHaveBeenLastCalledWith({ name: 'material-issues', query: {} });
    await view.get('[data-testid="issue-metal-processing-entry"]').trigger('click');
    expect(navigation.push).toHaveBeenLastCalledWith({
      name: 'workshop-metal-processing',
      query: { issue_id: 'issue-1' }
    });
  });
});
