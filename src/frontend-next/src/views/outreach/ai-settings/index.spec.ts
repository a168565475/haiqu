import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import {
  createAiKey,
  deleteAiKey,
  fetchAiSettings,
  testAiConnection,
  updateAiKey,
  updateAiSettings
} from '@/api/outreach';
import RowActions from '@/components/list/row-actions.vue';
import { button, mountListPage, rowActionKeys } from '@/test/list-page';
import AiSettings from './index.vue';

const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: (name: string) => permissions.has(name) }) }));
vi.mock('@/api/outreach', async importOriginal => ({
  ...(await importOriginal<object>()),
  fetchAiSettings: vi.fn(),
  updateAiSettings: vi.fn(),
  testAiConnection: vi.fn(),
  createAiKey: vi.fn(),
  updateAiKey: vi.fn(),
  deleteAiKey: vi.fn()
}));

const usage = { calls: 1, failed: 0, input_tokens: 12_000, output_tokens: 5, cost_usd: 0.01 };
const key = (id: string) => ({
  id,
  name: `账号 ${id}`,
  hint: 'sk-…ab12',
  is_active: true,
  last_error_code: '',
  balance_usd: null,
  calls_30d: 0,
  cost_usd: null,
  version: `"${id}"`
});
const pageData = () => ({
  data: {
    settings: {
      provider: 'openai',
      openai_model: 'model-a',
      openai_base_url: 'https://api.openai.com/v1',
      reasoning_effort: '',
      classify_replies: false,
      grading_rules: '',
      default_grading_rules: '默认标准',
      env_key_available: false,
      updated_by_name: ''
    },
    keys: [key('k1'), key('k2')],
    reasoning_choices: ['low'],
    models: [
      { id: 'model-a', name: 'A', input_price_per_m: 1, cached_price_per_m: 0.1, output_price_per_m: 2 },
      { id: 'model-b', name: 'B', input_price_per_m: 1, cached_price_per_m: 0.1, output_price_per_m: 2 }
    ],
    usage_today: usage,
    usage_30d: usage
  },
  etag: '"v1"'
});
const saved = {
  provider: 'openai',
  openai_model: 'model-b',
  openai_base_url: '',
  reasoning_effort: '',
  classify_replies: false,
  grading_rules: ''
};

let wrapper: VueWrapper;
const view = () => document.querySelector<HTMLElement>('.app-window-dialog')!;
const saveKey = async () => {
  view().querySelector<HTMLButtonElement>('[data-testid="save-key"]')!.click();
  await flushPromises();
};
const typeKey = async (value: string) => {
  const input = view().querySelector<HTMLInputElement>('input[data-testid="api-key"]')!;
  expect(input.type).toBe('password');
  input.value = value;
  input.dispatchEvent(new Event('input'));
  await flushPromises();
};

beforeEach(async () => {
  vi.clearAllMocks();
  permissions.clear();
  permissions.add('ai_gateway.view_aisettings').add('ai_gateway.change_aisettings');
  vi.mocked(fetchAiSettings).mockResolvedValue(pageData() as never);
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
});
const open = async () => {
  wrapper = (await mountListPage(AiSettings, '/list', [])).wrapper;
};

it('没有修改权限时看不到保存、添加和 Key 操作', async () => {
  permissions.delete('ai_gateway.change_aisettings');
  await open();
  expect(wrapper.find('[data-testid="save-ai"]').exists()).toBe(false);
  expect(wrapper.text()).not.toContain('添加 Key');
  expect(wrapper.findComponent(RowActions).exists()).toBe(false);
});

it('保存带版本号；没改过的分级标准和默认接口地址按空值提交', async () => {
  vi.mocked(updateAiSettings).mockResolvedValue(pageData() as never);
  await open();
  await wrapper.findAll('.model-card')[1].trigger('click');
  await wrapper.find('[data-testid="save-ai"]').trigger('click');
  await flushPromises();
  expect(updateAiSettings).toHaveBeenCalledWith(saved, '"v1"');
});

it('测试连接前先保存改动；保存失败就不测试', async () => {
  await open();
  await wrapper.findAll('.model-card')[1].trigger('click');
  vi.mocked(updateAiSettings).mockRejectedValueOnce(new Error('型号不可用'));
  await button(wrapper, '保存并测试连接').trigger('click');
  await flushPromises();
  expect(testAiConnection).not.toHaveBeenCalled();

  vi.mocked(updateAiSettings).mockResolvedValueOnce(pageData() as never);
  vi.mocked(testAiConnection).mockResolvedValue({ ok: false, error: '额度用完' } as never);
  await button(wrapper, '保存并测试连接').trigger('click');
  await flushPromises();
  expect(testAiConnection).toHaveBeenCalledWith(undefined);
  expect(wrapper.find('[data-testid="test-result"]').text()).toContain('额度用完');
});

it('添加 Key：失败原因留在窗口里，填过的 Key 每次提交后都清掉', async () => {
  await open();
  await button(wrapper, '添加 Key').trigger('click');
  await flushPromises();
  await typeKey('test-only-key');
  vi.mocked(createAiKey).mockRejectedValueOnce(new Error('格式不对'));
  await saveKey();
  expect(createAiKey).toHaveBeenCalledWith({ name: 'Key 3', api_key: 'test-only-key' });
  expect(view().textContent).toContain('格式不对');
  expect(view().querySelector<HTMLInputElement>('input[data-testid="api-key"]')!.value).toBe('');
});

it('换 Key 失败后重试用最新版本号', async () => {
  await open();
  wrapper.findComponent(RowActions).vm.$emit('select', 'replace');
  await flushPromises();
  const fresh = pageData();
  fresh.data.keys[0].version = '"k1-new"';
  vi.mocked(fetchAiSettings).mockResolvedValue(fresh as never);
  vi.mocked(updateAiKey).mockRejectedValueOnce(new Error('数据已被其他人修改'));
  await typeKey('test-only-key');
  await saveKey();
  expect(view().textContent).toContain('数据已被其他人修改');
  vi.mocked(updateAiKey).mockResolvedValueOnce(pageData() as never);
  await typeKey('test-only-key');
  await saveKey();
  expect(updateAiKey).toHaveBeenLastCalledWith('k1', { api_key: 'test-only-key' }, '"k1-new"');
});

it('第一条已是首选；删除要确认后带版本号提交', async () => {
  const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
  vi.mocked(deleteAiKey).mockResolvedValue(pageData() as never);
  await open();
  expect(rowActionKeys(wrapper)).toEqual(['test', 'balance', 'replace', 'rename', 'delete']);
  const second = wrapper.findAllComponents(RowActions)[1];
  second.vm.$emit('select', 'delete');
  await flushPromises();
  expect(deleteAiKey).not.toHaveBeenCalled();
  confirm.mockResolvedValueOnce('confirm' as never);
  second.vm.$emit('select', 'delete');
  await flushPromises();
  expect(deleteAiKey).toHaveBeenCalledWith('k2', '"k2"');
});
