import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import WageDetail from './index.vue';

const api = vi.hoisted(() => ({
  approve: vi.fn(),
  detail: vi.fn(),
  returnScheme: vi.fn(),
  submit: vi.fn(),
  withdraw: vi.fn()
}));
const router = vi.hoisted(() => ({ push: vi.fn() }));
const auth = vi.hoisted(() => ({
  user: {
    is_superuser: true,
    employee: { id: 'employee-1' },
    effective_access: { actions: {} as Record<string, { scopes: string[] }> }
  },
  denied: new Set<string>()
}));

vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { schemeId: 'scheme-1' } }),
  useRouter: () => router
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: auth.user, hasPermission: (name: string) => !auth.denied.has(name) })
}));
vi.mock('@/api/workshopReporting', () => ({
  approveWageScheme: api.approve,
  fetchWageScheme: api.detail,
  returnWageScheme: api.returnScheme,
  submitWageScheme: api.submit,
  withdrawWageScheme: api.withdraw
}));

const scheme = {
  id: 'scheme-1',
  scheme_number: 'GJ-202609-000002',
  status: 'PENDING_APPROVAL',
  status_display: '待审批',
  version: 1,
  revision: 2,
  can_create_change: false,
  can_decide: true,
  created_by_id: 'employee-1',
  production_task: { task_number: 'SC-001' },
  product: { name: '围炉桌', number: 'P-88', specification: '80cm' },
  workshop: { name: '金工车间' },
  crafts: [{ id: 'craft-1', name: '管材加工' }],
  effective_from: null,
  effective_to: null,
  declared_total: '0.6000',
  operation_product_name: '管材加工',
  remark: '首件确认后批量制作',
  created_by: '业务员 A',
  updated_at: '2026-09-28T07:20:00+08:00',
  lines: [
    {
      id: 'line-1',
      work_item_id: 'work-item-1',
      craft_id: 'craft-1',
      craft_name: '管材加工',
      operation_id: 'operation-1',
      operation_number: 'GX-001',
      operation_name: '切管',
      display_name: '前脚管-20*1.0*500',
      production_description: '按定位线精准下料',
      order_quantity: 2000,
      source_products: [
        { color: '红色', material: 'PE', quantity: 1000, unit: '张' },
        { color: '蓝色', material: 'PE', quantity: 1000, unit: '张' }
      ],
      required_quantity: '4000.0000',
      previous_price: '0.5000',
      revised_price: null,
      declared_price: '0.6000',
      status: 'ACTIVE',
      status_display: '正常',
      note: '首件确认后批量制作'
    }
  ],
  events: [
    {
      id: 'event-submit',
      action: 'SUBMITTED',
      action_display: '送审',
      scheme_revision: 2,
      actor: '业务员 A',
      comment: '',
      created_at: '2026-09-28T06:58:00+08:00'
    }
  ]
};

let wrapper: VueWrapper;
async function open(changes: object = {}) {
  api.detail.mockResolvedValue({ data: { ...scheme, ...changes }, etag: '"2"' });
  wrapper = mount(WageDetail, { global: { plugins: [ElementPlus] } });
  await flushPromises();
}
const labels = () => wrapper.findAll('button').map(item => item.text().trim());
async function press(text: string) {
  await wrapper
    .findAll('button')
    .find(item => item.text().trim() === text)!
    .trigger('click');
  await flushPromises();
}

beforeEach(() => {
  auth.user.is_superuser = true;
  auth.user.employee.id = 'employee-1';
  auth.user.effective_access.actions = {};
  auth.denied.clear();
  api.approve.mockResolvedValue({
    data: { ...scheme, status: 'APPROVED', status_display: '已批准', effective_from: '2026-09-28' },
    etag: '"3"'
  });
});

afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

describe('工价方案审批', () => {
  it('待审批时从修改进入原申请，使用当前版本完成撤回', async () => {
    api.withdraw.mockResolvedValueOnce({
      data: { ...scheme, status: 'DRAFT', can_withdraw: false, withdrawn_by_me: true },
      etag: '"3"'
    });
    await open({
      can_withdraw: true,
      scope_craft: { plan_category: 'CUTTING' },
      lines: [
        {
          ...scheme.lines[0],
          counting_mode: 'GROUP',
          counting_mode_display: '按组',
          cutting_components: [
            { component_identity: 'front', name: '床面', quantity_per_group: 1, unit: '片' },
            { component_identity: 'side', name: '侧片', quantity_per_group: 2, unit: '片' }
          ]
        }
      ]
    });
    expect(wrapper.get('.cutting-group-cell').text()).toBe('床面+1');
    expect(wrapper.get('[aria-label="工价明细"]').text()).toContain('按套');
    expect(labels()).not.toContain('提交');
    await press('修改');
    expect(api.withdraw).toHaveBeenCalledExactlyOnceWith('scheme-1', '"2"');
    expect(router.push).toHaveBeenCalledExactlyOnceWith({
      name: 'wage-scheme-change',
      params: { schemeId: 'scheme-1' }
    });
  });

  it('有全模块修改授权的普通管理者可代办，车间授权不扩大为他人草稿', async () => {
    const permission = 'workshop_reporting.change_wagescheme';
    auth.user.is_superuser = false;
    auth.user.employee.id = 'manager';
    auth.user.effective_access.actions[permission] = { scopes: ['MODULE'] };
    await open({ status: 'DRAFT', can_decide: false });
    expect(labels()).toContain('编辑');
    wrapper.unmount();

    auth.user.effective_access.actions[permission] = { scopes: ['WORKSHOP'] };
    await open({ status: 'DRAFT', can_decide: false });
    expect(labels()).not.toContain('编辑');
    wrapper.unmount();

    await open({ status: 'RETURNED', withdrawn_by_me: true });
    expect(labels()).toContain('编辑');
  });

  it('批准、退回只给现在轮到的人，提交和变更看权限', async () => {
    auth.user.is_superuser = false;
    await open();
    expect(labels()).toEqual(['返回列表', '退回', '批准']);
    wrapper.unmount();
    await open({ can_decide: false, status: 'PENDING_FINAL', status_display: '待总经理审批' });
    expect(wrapper.text()).toContain('待总经理审批');
    expect(labels()).toEqual(['返回列表']);
    wrapper.unmount();
    await open({ status: 'APPROVED', can_decide: false, can_create_change: true, pending_change_id: 'next' });
    expect(labels()).toEqual(['返回列表', '查看待处理变更', '变更工价']);
    await press('查看待处理变更');
    expect(router.push).toHaveBeenCalledWith({ name: 'wage-schemes', query: { detail: 'next' } });
    wrapper.unmount();
    auth.denied.add('workshop_reporting.submit_wagescheme');
    await open({ status: 'APPROVED', can_decide: false, can_create_change: true });
    expect(labels()).toEqual(['返回列表']);
    wrapper.unmount();
    await open({ status: 'DRAFT', can_decide: false });
    expect(labels()).toEqual(['返回列表', '编辑']);
  });

  it('显示明细、数量和金额，不展示版本', async () => {
    await open();
    const text = wrapper.text();
    for (const expected of [
      '订单量',
      '2,000 张',
      '制作工序描述',
      '按定位线精准下料',
      '4000',
      '首件确认后批量制作',
      '申报工序',
      '¥0.6',
      '2026-09-28 06:58',
      '围炉桌',
      'P-88',
      '80cm',
      '工序品名'
    ]) {
      expect(text).toContain(expected);
    }
    expect(text).not.toContain('4000.0000');
    expect(text).not.toContain('¥0.6000');
    expect(text).not.toContain('版本');
    const nameCell = wrapper.get('[aria-label="工价明细"] .el-table__body tbody tr td:first-child .cell');
    expect(nameCell.text()).toBe(scheme.lines[0].display_name);
  });

  it('不再填写生效日期，确认后直接批准', async () => {
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never);
    const prompt = vi.spyOn(ElMessageBox, 'prompt');
    await open();
    await press('批准');
    expect(prompt).not.toHaveBeenCalled();
    expect(confirm).toHaveBeenCalledWith(
      '确认批准当前工价方案？系统将自动确定生效日期。',
      '批准工价方案',
      expect.objectContaining({ confirmButtonText: '确认', cancelButtonText: '取消' })
    );
    expect(api.approve).toHaveBeenCalledWith('scheme-1', '"2"');
    expect(router.push).toHaveBeenCalledWith({ name: 'wage-schemes', query: { detail: 'scheme-1' } });
  });

  it('退回必须写原因，带当前版本提交；取消时不调用接口', async () => {
    const prompt = vi.spyOn(ElMessageBox, 'prompt').mockRejectedValueOnce('cancel');
    api.returnScheme.mockResolvedValue({ data: { ...scheme, status: 'RETURNED' }, etag: '"3"' });
    await open();
    await press('退回');
    expect(api.returnScheme).not.toHaveBeenCalled();
    prompt.mockResolvedValueOnce({ value: '单价偏高', action: 'confirm' } as never);
    await press('退回');
    expect(prompt.mock.lastCall![2]).toMatchObject({ inputPattern: /\S{2,}/ });
    expect(api.returnScheme).toHaveBeenCalledWith('scheme-1', '"2"', '单价偏高');
    expect(labels()).toContain('提交');
  });
});
