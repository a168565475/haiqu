import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import {
  createAiKey,
  deleteAiKey,
  fetchAiKeyBalance,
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
  fetchAiKeyBalance: vi.fn(),
  updateAiSettings: vi.fn(),
  testAiConnection: vi.fn(),
  createAiKey: vi.fn(),
  updateAiKey: vi.fn(),
  deleteAiKey: vi.fn()
}));

const usage = { calls: 1, failed: 0, input_tokens: 12_000, output_tokens: 5, cost_cny: 0.0671 };
const key = (id: string, provider = 'openai') => ({
  id,
  provider,
  name: `账号 ${id}`,
  hint: 'sk-…ab12',
  is_active: true,
  last_error_code: '',
  balance_usd: null as number | null,
  calls_30d: 0,
  cost_cny: null,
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
      { id: 'model-a', name: 'A', input_price_cny: 6.71, cached_price_cny: 0.671, output_price_cny: 13.42 },
      { id: 'model-b', name: 'B', input_price_cny: 6.71, cached_price_cny: 0.671, output_price_cny: 13.42 }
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
  expect(createAiKey).toHaveBeenCalledWith({ name: 'Key 3', api_key: 'test-only-key', provider: 'openai' });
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

const deep = { deepseek_model: 'ds-flash', deepseek_effort: 'low' };
const assistantPage = (own: boolean, keys = [key('a1')], current?: string) => {
  const { data } = pageData();
  const { provider, openai_model, openai_base_url, reasoning_effort } = data.settings;
  const settings = {
    provider: current ?? provider,
    openai_model,
    openai_base_url,
    reasoning_effort,
    own_connection: own,
    ...deep
  };
  const deepseek_models = ['ds-flash', 'ds-pro'].map(id => ({ ...data.models[0], id, name: id }));
  return {
    data: { data: { ...data, settings, keys, deepseek_models, deepseek_efforts: ['none', 'low', 'max'] } },
    headers: { etag: '"a-v1"' }
  };
};
const openAssistant = async (own: boolean, keys = [key('a1')], current?: string) => {
  permissions.clear();
  permissions.add('assistant.manage_assistant');
  vi.spyOn(apiClient, 'get').mockResolvedValue(assistantPage(own, keys, current));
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
  expect(wrapper.text()).not.toContain('假模型');
  const patch = vi.spyOn(apiClient, 'patch').mockResolvedValue(assistantPage(false));
  await wrapper.findAll('.model-card')[1].trigger('click');
  await wrapper.find('[data-testid="save-ai"]').trigger('click');
  await flushPromises();
  expect(patch).toHaveBeenCalledWith(
    `${base}settings/`,
    {
      provider: 'openai',
      own_connection: false,
      openai_model: 'model-b',
      openai_base_url: '',
      reasoning_effort: '',
      ...deep
    },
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
  expect(post).toHaveBeenCalledWith(`${base}keys/`, {
    name: 'Key 1',
    api_key: 'test-only-key',
    provider: 'openai'
  });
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

const writerPage = (writer: string, keys = [key('k1')], searcher = 'openai') => {
  const page = pageData();
  Object.assign(page.data.settings, {
    write_provider: writer,
    search_provider: searcher,
    write_model: 'ds-flash',
    write_effort: 'low'
  });
  const deepseek_models = ['ds-flash', 'ds-pro'].map(id => ({ ...page.data.models[0], id, name: `型号 ${id}` }));
  Object.assign(page.data, { keys, deepseek_models, deepseek_efforts: ['none', 'low', 'high'] });
  return page as never;
};
const radio = (group: string, label: string) =>
  wrapper
    .find(`[aria-label="${group}"]`)
    .findAll('.el-radio')
    .find(item => item.text() === label);

it('获客默认用 OpenAI，不写换家的说明', async () => {
  vi.mocked(fetchAiSettings).mockResolvedValue(writerPage('openai'));
  await open();
  expect(radio('写信用哪家', 'OpenAI')!.classes()).toContain('is-checked');
  expect(wrapper.text()).toContain('OpenAI 的型号');
  expect(wrapper.text()).not.toContain('DeepSeek 的 API Key');
});

it('获客换成 DeepSeek：说清哪些还得用 OpenAI，先加 Key 再保存；换回去也是这里', async () => {
  vi.mocked(fetchAiSettings).mockResolvedValue(writerPage('openai'));
  vi.mocked(fetchAiKeyBalance).mockResolvedValue('¥88.80');
  await open();
  await radio('写信用哪家', 'DeepSeek')!.find('input').setValue(true);
  expect(wrapper.text()).toContain('上网搜还是用 OpenAI 的 Key，没余额就用不了');
  expect(wrapper.text()).toContain('会提醒业务员仔细看');
  expect(wrapper.text()).toContain('账号 k1'); // OpenAI 的 Key 照样列着

  await wrapper
    .findAll('button')
    .filter(item => item.text() === '添加 Key')[0]
    .trigger('click');
  await flushPromises();
  expect(view().textContent).toContain('添加 DeepSeek 的 API Key');
  await typeKey('test-only-key');
  vi.mocked(createAiKey).mockResolvedValue(writerPage('openai', [key('k1'), key('d1', 'deepseek')]));
  await saveKey();
  expect(createAiKey).toHaveBeenCalledWith({ name: 'Key 1', api_key: 'test-only-key', provider: 'deepseek' });
  expect(wrapper.text()).toContain('¥88.80');
  expect(radio('写信用哪家', 'DeepSeek')!.classes()).toContain('is-checked'); // 加 Key 不冲掉没保存的选择

  const both = [key('k1'), key('d1', 'deepseek')];
  for (const [label, value] of [
    ['DeepSeek', 'deepseek'],
    ['OpenAI', 'openai']
  ]) {
    await radio('写信用哪家', label)!.find('input').setValue(true);
    vi.mocked(updateAiSettings).mockResolvedValue(writerPage(value, both));
    await wrapper.find('[data-testid="save-writer"]').trigger('click');
    await flushPromises();
    expect(vi.mocked(updateAiSettings).mock.lastCall![0]).toMatchObject({ provider: 'openai', write_provider: value });
  }
});

it('获客用 DeepSeek 时能选型号和思考强度；和 OpenAI 的型号互不影响', async () => {
  const both = [key('k1'), key('d1', 'deepseek')];
  vi.mocked(fetchAiSettings).mockResolvedValue(writerPage('deepseek', both));
  vi.mocked(updateAiSettings).mockResolvedValue(writerPage('deepseek', both));
  vi.mocked(fetchAiKeyBalance).mockResolvedValue('');
  await open();
  const pro = wrapper.findAll('.model-card').find(item => item.text().includes('型号 ds-pro'))!;
  await pro.trigger('click');
  expect(pro.classes()).toContain('is-on');
  const efforts = wrapper.find('[aria-label="写信的思考强度"]').findAll('.el-radio-button');
  expect(efforts.map(item => item.text())).toEqual(['不思考', '低', '高']);
  await efforts[2].find('input').setValue(true);
  await wrapper.find('[data-testid="save-writer"]').trigger('click');
  await flushPromises();
  expect(vi.mocked(updateAiSettings).mock.lastCall![0]).toEqual({
    provider: 'openai',
    openai_model: 'model-a',
    openai_base_url: '',
    reasoning_effort: '',
    write_provider: 'deepseek',
    search_provider: 'openai',
    write_model: 'ds-pro',
    write_effort: 'high'
  });
});

it('上网搜另选一家：只换它也要 DeepSeek 的 Key，写信的不跟着变', async () => {
  vi.mocked(fetchAiSettings).mockResolvedValue(writerPage('openai', [key('k1'), key('d1', 'deepseek')]));
  vi.mocked(updateAiSettings).mockResolvedValue(writerPage('openai', [key('k1')], 'deepseek'));
  vi.mocked(fetchAiKeyBalance).mockResolvedValue('');
  await open();
  await radio('上网搜用哪家', 'DeepSeek')!.find('input').setValue(true);
  expect(wrapper.text()).toContain('上网搜只有 DeepSeek Flash 能做，搜索不另收钱');
  expect(wrapper.text()).toContain('DeepSeek 的 API Key');
  expect(wrapper.find('[aria-label="写信的思考强度"]').exists()).toBe(false);
  await wrapper.find('[data-testid="save-writer"]').trigger('click');
  await flushPromises();
  expect(vi.mocked(updateAiSettings).mock.lastCall![0]).toMatchObject({
    write_provider: 'openai',
    search_provider: 'deepseek'
  });
  expect(wrapper.text()).toContain('DeepSeek 没有可用的 Key，获客上网搜现在都用不了');
});

it('换成了 DeepSeek 却没有能用的 Key 时写明用不了', async () => {
  vi.mocked(fetchAiSettings).mockResolvedValue(writerPage('deepseek', [key('k1')]));
  await open();
  expect(wrapper.text()).toContain('DeepSeek 没有可用的 Key，获客写信、检查、翻译现在都用不了');
});

it('换成 DeepSeek：只列它的 Key 和型号，OpenAI 那份原样留着一起提交', async () => {
  await openAssistant(false, [key('a1'), key('d1', 'deepseek')]);
  await connection('DeepSeek').find('input').setValue(true);
  expect(wrapper.text()).toContain('账号 d1');
  expect(wrapper.text()).not.toContain('账号 a1');
  expect(wrapper.text()).not.toContain('沿用获客的');
  expect(wrapper.text()).not.toContain('正在用'); // 还没保存
  expect(rowActionKeys(wrapper)).toEqual(['test', 'replace', 'rename', 'delete']);
  await wrapper.findAll('.model-card')[1].trigger('click');
  const highest = wrapper.findAll('.el-radio-button').find(item => item.text() === '最高')!;
  await highest.find('input').setValue(true);
  const moved = assistantPage(false, [key('d1', 'deepseek')], 'deepseek');
  const patch = vi.spyOn(apiClient, 'patch').mockResolvedValue(moved);
  await wrapper.find('[data-testid="save-ai"]').trigger('click');
  await flushPromises();
  expect(patch.mock.calls[0][1]).toEqual({
    provider: 'deepseek',
    own_connection: false,
    openai_model: 'model-a',
    openai_base_url: '',
    reasoning_effort: '',
    deepseek_model: 'ds-pro',
    deepseek_effort: 'max'
  });
  expect(wrapper.text()).toContain('正在用');
});

it('给 DeepSeek 加 Key 要说明是哪一家的；测试后写出账号余额', async () => {
  await openAssistant(false, [key('a1')]);
  await connection('DeepSeek').find('input').setValue(true);
  await button(wrapper, '添加 Key').trigger('click');
  await flushPromises();
  expect(view().textContent).toContain('添加 DeepSeek 的 API Key');
  await typeKey('test-only-key');
  const added = assistantPage(false, [key('a1'), key('d1', 'deepseek')]);
  const post = vi.spyOn(apiClient, 'post').mockResolvedValue(added);
  await saveKey();
  expect(post).toHaveBeenCalledWith(`${base}keys/`, { name: 'Key 1', api_key: 'test-only-key', provider: 'deepseek' });
  const answer = { ok: true, key_name: '账号 d1', model: 'm', latency_ms: 900, reply: 'hi', balance: '¥99.93' };
  post.mockResolvedValue({ data: { data: answer } });
  vi.spyOn(apiClient, 'get').mockResolvedValue(added);
  wrapper.findComponent(RowActions).vm.$emit('select', 'test');
  await flushPromises();
  expect(wrapper.find('[data-testid="test-result"]').text()).toContain('账号余额 ¥99.93');
});

it('正在用 DeepSeek 却没有能用的 Key 时写明用不了，别家有 Key 也不算', async () => {
  await openAssistant(true, [key('a1'), { ...key('d1', 'deepseek'), is_active: false }], 'deepseek');
  expect(wrapper.text()).toContain('企业智能体没有可用的 Key，现在用不了。请添加或启用一个，或者换回 OpenAI。');
});

it('DeepSeek 的 Key 自己带出账号余额：快没钱的标红，查不到的写明', async () => {
  const three = [key('d1', 'deepseek'), key('d2', 'deepseek'), key('d3', 'deepseek')];
  const shown: Record<string, string> = { d1: '¥366.02', d2: '¥8.50' };
  await openAssistant(false, three, 'deepseek');
  const page = assistantPage(false, three, 'deepseek');
  const get = vi.spyOn(apiClient, 'get').mockImplementation((async (url: string) => {
    const id = /keys\/(.+)\/balance\//.exec(url)?.[1];
    if (!id) return page;
    if (!shown[id]) throw new Error('连不上');
    return { data: { data: { balance: shown[id] } } };
  }) as never);
  await button(wrapper, '刷新').trigger('click');
  await flushPromises();
  expect(get).toHaveBeenCalledWith(`${base}keys/d1/balance/`);
  const cells = wrapper.findAll('.el-table__body tr').map(row => row.findAll('td')[6]);
  expect(cells.map(cell => cell.text())).toEqual(['¥366.02', '¥8.50', '查不到']);
  expect(cells.map(cell => cell.find('.text-danger').exists())).toEqual([false, true, false]);
});

it('价格、花费、余额都按人民币；OpenAI 的余额写明抄的是多少美元', async () => {
  const recorded = {
    ...key('k1'),
    balance_usd: 20,
    balance_cny: 134.2,
    spent_since_balance_cny: 8.39,
    remaining_cny: 125.81
  };
  const page = pageData();
  page.data.keys = [recorded];
  vi.mocked(fetchAiSettings).mockResolvedValue(page as never);
  await open();
  expect(wrapper.text()).toContain('输入 ¥6.71');
  expect(wrapper.text()).toContain('缓存 ¥0.67');
  expect(wrapper.text()).toContain('约 ¥125.81');
  expect(wrapper.text()).toContain('¥0.0671');
  expect(wrapper.text()).not.toContain('$');
});
