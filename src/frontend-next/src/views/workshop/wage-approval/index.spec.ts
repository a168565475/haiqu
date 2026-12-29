import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus, { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import WageApproval from './index.vue';

const api = vi.hoisted(() => ({ detail: vi.fn(), approve: vi.fn(), back: vi.fn(), read: vi.fn() }));
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: { schemeId: 'scheme-1' }, query: { notification: 'notice-1' } })
}));
vi.mock('@/api/workshopReporting', () => ({
  fetchWageScheme: api.detail,
  approveWageScheme: api.approve,
  returnWageScheme: api.back
}));
vi.mock('@/api/notifications', () => ({ markNotificationRead: api.read }));

const line = {
  id: '1',
  operation_name: '铆交叉',
  display_name: '铆交叉',
  production_description: '',
  note: '',
  previous_price: '0.1000',
  unit_price: '0.0400',
  times_per_product: 3,
  declared_price: '0.1200',
  required_quantity: '1200.0000',
  status: 'ACTIVE'
};
const scheme = {
  id: 'scheme-1',
  status: 'PENDING_FINAL',
  status_display: '待总经理审批',
  can_decide: true,
  created_by: '装配主任',
  remark: '',
  parent_scheme: null,
  product: { name: '五档椅' },
  workshop: { name: '装配车间' },
  scope_craft: { plan_category: 'ASSEMBLY' },
  production_task: { task_number: 'HT26205' },
  declared_total: '0.1200',
  estimated_total: '144.0000',
  lines: [line, { ...line, id: '2', operation_name: '作废的', status: 'VOID' }],
  events: [{ id: 'e1', action: 'FORWARDED', action_display: '厂长批准', actor: '厂长甲', comment: '', created_at: '' }]
};
const saved = (extra = {}, etag = '"1"') => ({ data: { ...scheme, ...extra }, etag });
let wrapper: VueWrapper;
async function open() {
  wrapper = mount(WageApproval, { global: { plugins: [ElementPlus] } });
  await flushPromises();
}
const button = (text: string) => wrapper.findAll('button').find(item => item.text() === text);
const press = async (text: string) => {
  await button(text)!.trigger('click');
  await flushPromises();
};

beforeEach(() => {
  vi.resetAllMocks();
  api.detail.mockResolvedValue(saved());
  api.read.mockResolvedValue({});
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
});

describe('手机上审批工价', () => {
  it('写明单价、次数、合计和厂长批过了，点一下就批准', async () => {
    api.approve.mockResolvedValue(saved({ status: 'APPROVED', can_decide: false }));
    await open();
    expect(wrapper.findAll('[data-testid="approval-line"]')).toHaveLength(1);
    expect(wrapper.text()).toContain('0.04 × 3 次');
    expect(wrapper.text()).toContain('¥0.12');
    expect(wrapper.text()).toContain('¥144');
    expect(wrapper.text()).toContain('厂长甲批准，转总经理');
    expect(api.read).toHaveBeenCalledWith('notice-1');
    await press('批准');
    expect(api.approve).toHaveBeenCalledExactlyOnceWith('scheme-1', '"1"');
    expect(wrapper.get('[data-testid="approval-result"]').text()).toBe('已批准，工价今天开始生效。');
    expect(button('批准')).toBeUndefined();
  });

  it('厂长批完说明还要等总经理', async () => {
    api.detail.mockResolvedValue(saved({ status: 'PENDING_APPROVAL', status_display: '待审批' }));
    api.approve.mockResolvedValue(saved({ can_decide: false }));
    await open();
    await press('批准');
    expect(wrapper.text()).toContain('接下来等总经理批准');
  });

  it('退回要写原因，取消就什么都不做', async () => {
    const prompt = vi.spyOn(ElMessageBox, 'prompt').mockRejectedValueOnce('cancel');
    api.back.mockResolvedValue(saved({ status: 'RETURNED', can_decide: false }));
    await open();
    await press('退回');
    expect(api.back).not.toHaveBeenCalled();
    prompt.mockResolvedValueOnce({ value: '单价高了', action: 'confirm' } as never);
    await press('退回');
    expect(api.back).toHaveBeenCalledWith('scheme-1', '"1"', '单价高了');
    expect(wrapper.text()).toContain('已退回，车间会收到通知');
  });

  it('批准没成时留在原处说明原因，可以再点', async () => {
    api.approve.mockRejectedValue({
      isAxiosError: true,
      response: { status: 409, data: { error: { message: '方案已变化。' } } }
    });
    await open();
    await press('批准');
    expect(wrapper.get('[role="alert"]').text()).toBe('方案已变化。');
    expect(button('批准')).toBeDefined();
  });

  it('不该这个人批的，只写明到了哪一步，没有按钮', async () => {
    api.detail.mockResolvedValue(saved({ can_decide: false }));
    await open();
    expect(wrapper.get('[data-testid="approval-result"]').text()).toBe('现在不用你审批：待总经理审批。');
    expect(button('批准')).toBeUndefined();
  });
});
