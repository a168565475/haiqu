import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElMessage } from 'element-plus';
import { beforeEach, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import { notificationRoute } from '@/utils/notificationTarget';
import RemindersPanel from './reminders-panel.vue';

vi.mock('@/api/businessPurchasing');
vi.mock('@/stores/auth', () => ({ useAuthStore: vi.fn() }));

const rule = {
  enabled: true,
  delivery_days: [7, 3, 0],
  invoice_days: 3,
  last_run_on: null,
  missed: ['跟单乙'],
  today: [{ name: '业务甲', title: '快到交期 1 张', body: '快到交期：T1 还有 3 天' }]
};
async function open() {
  const wrapper = mount(RemindersPanel, { global: { plugins: [ElementPlus] } });
  await flushPromises();
  const press = async (text: string) => {
    await wrapper
      .findAll('button')
      .find(item => item.text() === text)!
      .trigger('click');
    await flushPromises();
  };
  return { wrapper, press };
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.fetchReminderRule).mockResolvedValue(rule);
});

it('顿号、逗号都认；不是数字的不提交；能马上发一次', async () => {
  const { wrapper, press } = await open();
  expect(wrapper.text()).toContain('T1 还有 3 天');
  expect(wrapper.text()).toContain('跟单乙 没有查看采购订单的权限');
  const days = wrapper.find('input[aria-label="交期前几天提醒"]');
  const warn = vi.spyOn(ElMessage, 'warning').mockReturnValue({} as never);
  await days.setValue('七天');
  await press('保存');
  expect(warn).toHaveBeenCalled();
  expect(api.saveReminderRule).not.toHaveBeenCalled();
  await days.setValue('10,5、0');
  vi.mocked(api.saveReminderRule).mockResolvedValue(rule);
  await press('保存');
  expect(api.saveReminderRule).toHaveBeenCalledWith({ enabled: true, delivery_days: [10, 5, 0], invoice_days: 3 });
  vi.mocked(api.sendReminders).mockResolvedValue(1);
  await press('现在就发');
  expect(api.sendReminders).toHaveBeenCalled();
});

it('点消息进采购工作台', () => {
  const id = '11111111-1111-4111-8111-111111111111';
  const target = { target_key: 'biz-workbench', route_name: 'biz-workbench', object_id: id, params: {} };
  expect(notificationRoute('BIZ_PURCHASING', target)).toEqual({ name: 'biz-workbench', params: {} });
});
