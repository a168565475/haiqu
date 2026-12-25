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
import { apiClient } from '@/api/request';
import RowActions from '@/components/list/row-actions.vue';
import { button, mountListPage, rowActionKeys } from '@/test/list-page';
import AiModels from './index.vue';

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
  reasoning_effort: ''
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
  wrapper = (await mountListPage(AiModels, '/list', [])).wrapper;
};

it('没有修改权限时看不到保存、添加和 Key 操作', async () => {
  permissions.delete('ai_gateway.change_aisettings');
  await open();
  expect(wrapper.find('[data-testid="save-ai"]').exists()).toBe(false);
  expect(wrapper.text()).not.toContain('添加 Key');
  expect(wrapper.findComponent(RowActions).exists()).toBe(false);
});

it('保存带版本号；默认接口地址按空值提交，不带获客专用的两项', async () => {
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

const assistantPage = (own: boolean, keys = [key('a1')]) => {
  const { data } = pageData();
  const { provider, openai_model, openai_base_url, reasoning_effort } = data.settings;
  const settings = { provider, openai_model, openai_base_url, reasoning_effort, own_connection: own };
  return { data: { data: { ...data, settings, keys } }, headers: { etag: '"a-v1"' } };
};
const openAssistant = async (own: boolean, keys = [key('a1')]) => {
  permissions.clear();
  permissions.add('assistant.manage_assistant');
  vi.spyOn(apiClient, 'get').mockResolvedValue(assistantPage(own, keys));
  await open();
};
const connection = (label: string) => wrapper.findAll('.el-radio').find(item => item.text() === label)!;
const base = '/api/v1/assistant/model-settings/';

it('只管智能体的人看不到获客的 Key，也不去读', async () => {
  await openAssistant(true);
  expect(fetchAiSettings).not.toHaveBeenCalled();
  const titles = wrapper.findAll('h2').map(item => item.text());
  expect(titles).toContain('企业智能体');
  expect(titles).not.toContain('获客');
});

it('沿用获客的：不显示 Key 和地址，型号照样能单独选', async () => {
  await openAssistant(false);
  expect(wrapper.text()).not.toContain('添加 Key');
  expect(wrapper.text()).not.toContain('接口地址');
  expect(wrapper.text()).not.toContain('模型供应商');
  const patch = vi.spyOn(apiClient, 'patch').mockResolvedValue(assistantPage(false));
  await wrapper.findAll('.model-card')[1].trigger('click');
  await wrapper.find('[data-testid="save-ai"]').trigger('click');
  await flushPromises();
  expect(patch).toHaveBeenCalledWith(
    `${base}settings/`,
    { own_connection: false, openai_model: 'model-b', openai_base_url: '', reasoning_effort: '' },
    { headers: { 'If-Match': '"a-v1"' } }
  );
});

it('换成单独设置：先加 Key、先测 Key 都不会把选择冲掉，也不会提前生效', async () => {
  await openAssistant(false, []);
  await connection('单独设置').find('input').setValue(true);
  const patch = vi.spyOn(apiClient, 'patch');
  const post = vi.spyOn(apiClient, 'post').mockResolvedValue(assistantPage(false));
  await button(wrapper, '添加 Key').trigger('click');
  await flushPromises();
  await typeKey('test-only-key');
  await saveKey();
  expect(post).toHaveBeenCalledWith(`${base}keys/`, { name: 'Key 1', api_key: 'test-only-key' });
  expect(wrapper.text()).not.toContain('正在用'); // 还没换过去
  expect(connection('单独设置').classes()).toContain('is-checked');

  post.mockResolvedValue({
    data: { data: { ok: true, key_name: '账号 a1', model: 'm', latency_ms: 900, reply: 'hi' } }
  });
  vi.spyOn(apiClient, 'get').mockResolvedValue(assistantPage(false));
  wrapper.findComponent(RowActions).vm.$emit('select', 'test');
  await flushPromises();
  expect(post).toHaveBeenLastCalledWith(`${base}test/`, { key_id: 'a1' }, { timeout: 150_000 });
  expect(connection('单独设置').classes()).toContain('is-checked');
  expect(patch).not.toHaveBeenCalled();
});

it('单独设置却没有能用的 Key 时写明用不了；有没保存的改动，关窗口前先问', async () => {
  await openAssistant(true, [{ ...key('a1'), is_active: false }]);
  expect(wrapper.text()).toContain('企业智能体没有可用的 Key，现在用不了');
  const page = wrapper.findComponent(AiModels).vm as unknown as { canClose: () => Promise<boolean> };
  expect(await page.canClose()).toBe(true);
  await connection('沿用获客的').find('input').setValue(true);
  const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
  expect(await page.canClose()).toBe(false);
  confirm.mockResolvedValueOnce('confirm' as never);
  expect(await page.canClose()).toBe(true);
});

it('沿用获客的时测试连接，不显示获客的 Key 叫什么', async () => {
  await openAssistant(false);
  const answer = { ok: true, key_name: '', model: 'm', latency_ms: 900, reply: 'hi' };
  vi.spyOn(apiClient, 'post').mockResolvedValue({ data: { data: answer } });
  await button(wrapper, '保存并测试连接').trigger('click');
  await flushPromises();
  expect(wrapper.find('[data-testid="test-result"]').text()).toContain('用的是获客的 Key');
});
