import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElMessage } from 'element-plus';
import { beforeEach, expect, it, vi } from 'vitest';
import * as api from '@/api/businessPurchasing';
import RobotPanel from './robot-panel.vue';

vi.mock('@/api/businessPurchasing');
vi.mock('@/stores/auth', () => ({ useAuthStore: vi.fn() }));

async function open(configured: boolean) {
  vi.mocked(api.fetchRobot).mockResolvedValue({ enabled: false, configured, last: null });
  const wrapper = mount(RobotPanel, { global: { plugins: [ElementPlus] } });
  await flushPromises();
  const button = (text: string) => wrapper.findAll('button').find(item => item.text() === text);
  return { wrapper, button };
}

beforeEach(() => vi.clearAllMocks());

it('没填过不能试发；存完清空，不留在页面上', async () => {
  const { wrapper, button } = await open(false);
  expect(button('发一条试试')).toBeUndefined();
  const [webhook, secret] = [wrapper.find('[aria-label="机器人地址"]'), wrapper.find('[aria-label="加签密钥"]')];
  expect([webhook, secret].map(item => item.attributes('type'))).toEqual(['password', 'password']);
  await webhook.setValue('地址');
  await secret.setValue('密钥');
  vi.mocked(api.saveRobot).mockResolvedValue({ enabled: false, configured: true, last: null });
  await button('保存')!.trigger('click');
  await flushPromises();
  expect(api.saveRobot).toHaveBeenCalledWith({ enabled: false, webhook: '地址', secret: '密钥' });
  expect((webhook.element as HTMLInputElement).value).toBe('');
  expect(webhook.attributes('placeholder')).toContain('已经填好');
});

it('试发没成，告诉他原因', async () => {
  const { button } = await open(true);
  const failed = vi.spyOn(ElMessage, 'error').mockReturnValue({} as never);
  vi.mocked(api.tryRobot).mockRejectedValue(new Error('x'));
  await button('发一条试试')!.trigger('click');
  await flushPromises();
  expect(failed).toHaveBeenCalledWith('没发出去，请重试。');
});
