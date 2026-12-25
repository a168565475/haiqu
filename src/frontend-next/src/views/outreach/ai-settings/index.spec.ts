import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { fetchAiSettings, updateAiSettings } from '@/api/outreach';
import { button, mountListPage } from '@/test/list-page';
import ReplyRules from './index.vue';

const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: (name: string) => permissions.has(name) }) }));
vi.mock('@/api/outreach', async importOriginal => ({
  ...(await importOriginal<object>()),
  fetchAiSettings: vi.fn(),
  updateAiSettings: vi.fn()
}));

const result = (rules = '') => ({
  data: { settings: { classify_replies: false, grading_rules: rules, default_grading_rules: '默认标准' } },
  etag: '"v1"'
});
let wrapper: VueWrapper;
const open = async (rules = '') => {
  vi.mocked(fetchAiSettings).mockResolvedValue(result(rules) as never);
  wrapper = (await mountListPage(ReplyRules, '/list', [])).wrapper;
};

beforeEach(() => {
  vi.clearAllMocks();
  permissions.clear();
  permissions.add('ai_gateway.view_aisettings').add('ai_gateway.change_aisettings');
});
afterEach(() => wrapper.unmount());

it('只提交这两项，型号和 Key 不在这里；没改过的标准按空值存', async () => {
  await open();
  expect(wrapper.text()).not.toContain('Key');
  expect(wrapper.find('textarea').element.value).toBe('默认标准');
  vi.mocked(updateAiSettings).mockResolvedValue(result() as never);
  await wrapper.find('.el-switch input').setValue(true);
  await wrapper.find('[data-testid="save-rules"]').trigger('click');
  await flushPromises();
  expect(updateAiSettings).toHaveBeenCalledWith({ classify_replies: true, grading_rules: '' }, '"v1"');
});

it('改过的标准可以恢复默认', async () => {
  await open('自己的标准');
  await button(wrapper, '恢复默认').trigger('click');
  expect(wrapper.find('textarea').element.value).toBe('默认标准');
});

it('没有修改权限时没有保存', async () => {
  permissions.delete('ai_gateway.change_aisettings');
  await open();
  expect(wrapper.find('[data-testid="save-rules"]').exists()).toBe(false);
});
