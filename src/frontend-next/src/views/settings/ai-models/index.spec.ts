import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessage, ElMessageBox, ElSelect } from 'element-plus';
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
import { button, mountListPage } from '@/test/list-page';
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
const deepseek_models = ['ds-flash', 'ds-pro'].map(id => ({
  id,
  name: `型号 ${id}`,
  input_price_cny: 2,
  cached_price_cny: 0.04,
  output_price_cny: 8
}));
const pageData = (settings: object = {}, keys = [key('k1'), key('k2')]) => ({
  data: {
    settings: {
      provider: 'openai',
      openai_model: 'model-a',
      openai_base_url: 'https://api.openai.com/v1',
      reasoning_effort: '',
      write_provider: 'openai',
      search_provider: 'openai',
      write_model: 'ds-flash',
      write_effort: 'low',
      classify_replies: false,
      grading_rules: '',
      default_grading_rules: '默认标准',
      env_key_available: false,
      updated_by_name: '',
      ...settings
    },
    keys,
    reasoning_choices: ['low'],
    models: [
      { id: 'model-a', name: 'A', input_price_cny: 6.71, cached_price_cny: 0.671, output_price_cny: 13.42 },
      { id: 'model-b', name: 'B', input_price_cny: 6.71, cached_price_cny: 0.671, output_price_cny: 13.42 }
    ],
    deepseek_models,
    deepseek_efforts: ['none', 'low', 'high'],
    usage_today: usage,
    usage_30d: usage
  },
  etag: '"v1"'
});
const outreach = (settings: object = {}, keys?: Array<ReturnType<typeof key>>) => pageData(settings, keys) as never;
const both = [key('k1'), key('d1', 'deepseek')];

/** 企业智能体的接口，和获客的各是各的 */
const assistantPage = (settings: object = {}, keys = [key('a1')]) => {
  const { data } = pageData();
  const { provider, openai_model, openai_base_url, reasoning_effort } = data.settings;
  const own = { own_connection: false, deepseek_model: 'ds-flash', deepseek_effort: 'low' };
  const merged = { provider, openai_model, openai_base_url, reasoning_effort, ...own, ...settings };
  return { data: { data: { ...data, settings: merged, keys } }, headers: { etag: '"a-v1"' } };
};
const base = '/api/v1/assistant/model-settings/';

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
/** 添加 Key 的窗口里选给谁用、哪家 */
const pick = async (label: string) => {
  const found = [...view().querySelectorAll<HTMLElement>('.el-radio')].find(
    item => item.textContent?.trim() === label
  )!;
  found.querySelector('input')!.click();
  await flushPromises();
};

beforeEach(() => {
  vi.clearAllMocks();
  permissions.clear();
  permissions.add('ai_gateway.view_aisettings').add('ai_gateway.change_aisettings');
  vi.mocked(fetchAiSettings).mockResolvedValue(outreach());
  vi.mocked(fetchAiKeyBalance).mockResolvedValue('');
});
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
});
const open = async () => {
  wrapper = (await mountListPage(AiModels, '/list', [])).wrapper;
};
const openAssistant = async (settings: object = {}, keys = [key('a1')], alone = true) => {
  if (alone) permissions.clear();
  permissions.add('assistant.manage_assistant');
  vi.spyOn(apiClient, 'get').mockResolvedValue(assistantPage(settings, keys));
  await open();
};

const row = (name: string) => wrapper.find(`section[aria-label="${name}"]`);
const provider = (name: string, label: string) =>
  row(name)
    .findAll('.el-radio-button')
    .find(item => item.text() === label)!;
const useProvider = (name: string, label: string) => provider(name, label).find('input').setValue(true);
const chosen = (name: string) => row(name).find('.el-radio-button.is-active').text();
const status = (name: string) => row(name).find('.status').text();
const select = async (label: string, value: string) => {
  const found = wrapper.findAllComponents(ElSelect).find(item => item.attributes('aria-label') === label);
  (found ?? wrapper.findAllComponents(ElSelect).find(item => item.props('ariaLabel') === label))!.vm.$emit(
    'update:modelValue',
    value
  );
  await flushPromises();
};
const save = async () => {
  await wrapper.find('[data-testid="save-ai"]').trigger('click');
  await flushPromises();
};
const press = async (label: string) => {
  await button(wrapper, label).trigger('click');
  await flushPromises();
};
const act = async (index: number, action: string) => {
  wrapper.findAllComponents(RowActions)[index].vm.$emit('select', action);
  await flushPromises();
};

it('没有修改权限时看不到保存、测试、添加和 Key 操作，也改不了', async () => {
  permissions.delete('ai_gateway.change_aisettings');
  await open();
  expect(wrapper.find('[data-testid="save-ai"]').exists()).toBe(false);
  expect(wrapper.text()).not.toContain('测试连接');
  expect(wrapper.text()).not.toContain('添加 Key');
  expect(wrapper.findComponent(RowActions).exists()).toBe(false);
  expect(
    row('获客：写信')
      .findAll('input')
      .every(item => item.attributes('disabled') !== undefined)
  ).toBe(true);
});

it('一行一件事：获客两行、企业智能体一行，都是选用哪家、型号、思考强度，再看现在', async () => {
  await openAssistant({}, [key('a1')], false);
  const names = ['获客：写信', '获客：上网搜', '企业智能体'];
  expect(names.map(chosen)).toEqual(['OpenAI', 'OpenAI', 'OpenAI']);
  expect(names.map(status)).toEqual(['正常', '正常', '正常']);
  expect(wrapper.text()).not.toContain('推理强度');
  expect(wrapper.findAll('[data-testid="save-ai"]')).toHaveLength(1);
});

it('只管智能体的人看不到获客的行、Key 和花费，也不去读', async () => {
  await openAssistant({ own_connection: true });
  expect(fetchAiSettings).not.toHaveBeenCalled();
  expect(row('企业智能体').exists()).toBe(true);
  expect(wrapper.text()).not.toContain('获客：');
  expect(wrapper.text()).toContain('账号 a1');
  expect(wrapper.text()).not.toContain('账号 k1');
});

it('一次存完，各存各的：没改的不提交，默认接口地址按空值提交', async () => {
  await openAssistant({}, [key('a1')], false);
  const patch = vi.spyOn(apiClient, 'patch').mockResolvedValue(assistantPage());
  vi.mocked(updateAiSettings).mockResolvedValue(outreach({ openai_model: 'model-b' }));
  expect(wrapper.find('[data-testid="save-ai"]').attributes('disabled')).toBeDefined();
  await select('获客：写信的型号', 'model-b');
  expect(status('获客：写信')).toBe('还没保存');
  expect(status('获客：上网搜')).toBe('正常');
  await save();
  const shared = { provider: 'openai', openai_model: 'model-b', openai_base_url: '', reasoning_effort: '' };
  const writing = { write_provider: 'openai', search_provider: 'openai', write_model: 'ds-flash', write_effort: 'low' };
  expect(updateAiSettings).toHaveBeenCalledWith({ ...shared, ...writing }, '"v1"');
  expect(patch).not.toHaveBeenCalled();
  expect(status('获客：写信')).toBe('正常');
});

it('哪一行没存成写在哪一行，存成的不退回', async () => {
  await openAssistant({}, [key('a1')], false);
  vi.spyOn(apiClient, 'patch').mockResolvedValue(assistantPage({ openai_model: 'model-b' }));
  vi.mocked(updateAiSettings).mockRejectedValue(new Error('获客还没有 DeepSeek 的 Key'));
  const said = vi.spyOn(ElMessage, 'error');
  await useProvider('获客：上网搜', 'DeepSeek');
  await select('企业智能体的型号', 'model-b');
  await save();
  expect(row('获客：上网搜').text()).toContain('没存成：获客还没有 DeepSeek 的 Key');
  expect(status('获客：写信')).toBe('正常');
  expect(status('企业智能体')).toBe('正常');
  expect(said).toHaveBeenCalledWith('获客：上网搜没有存成，原因写在那一行下面');
  await useProvider('获客：上网搜', 'OpenAI'); // 又改了就不再写上一次的原因
  expect(row('获客：上网搜').text()).not.toContain('没存成');
});

it('测试连接前先保存；没存成就不测，测完写在各行里', async () => {
  await open();
  await select('获客：写信的型号', 'model-b');
  vi.mocked(updateAiSettings).mockRejectedValueOnce(new Error('型号不可用'));
  await press('测试连接');
  expect(testAiConnection).not.toHaveBeenCalled();

  vi.mocked(updateAiSettings).mockResolvedValueOnce(outreach());
  vi.mocked(testAiConnection).mockResolvedValue({ ok: false, error: '额度用完' } as never);
  await press('测试连接');
  expect(testAiConnection).toHaveBeenCalledTimes(1); // 两行用同一家，测一次就够
  expect(testAiConnection).toHaveBeenCalledWith(undefined);
  for (const name of ['获客：写信', '获客：上网搜']) {
    expect(status(name)).toBe('连不上');
    expect(row(name).text()).toContain('额度用完');
  }
});

it('写信和上网搜用的不是一家时两家都测，DeepSeek 要说是哪个 Key', async () => {
  vi.mocked(fetchAiSettings).mockResolvedValue(outreach({ write_provider: 'deepseek' }, both));
  const answer = { ok: true, key_name: '账号 d1', model: 'm', latency_ms: 900, reply: 'hi', balance: '¥99.93' };
  vi.mocked(testAiConnection).mockImplementation(async id => (id ? answer : { ok: false, error: '没余额' }) as never);
  await open();
  await press('测试连接');
  expect(
    vi
      .mocked(testAiConnection)
      .mock.calls.map(([id]) => id)
      .sort()
  ).toEqual(['d1', undefined]);
  expect(row('获客：写信').text()).toContain('连接正常：用的是「账号 d1」，型号 m，0.9 秒，账号余额 ¥99.93');
  expect(row('获客：上网搜').text()).toContain('没余额');
});

it('智能体沿用获客的连接时，测试结果不显示获客的 Key 叫什么', async () => {
  await openAssistant();
  const answer = { ok: true, key_name: '', model: 'm', latency_ms: 900, reply: 'hi' };
  vi.spyOn(apiClient, 'post').mockResolvedValue({ data: { data: answer } });
  await press('测试连接');
  expect(row('企业智能体').text()).toContain('用的是获客的 Key');
});

it('添加 Key 要选给谁用、哪家；失败原因留在窗口里，填过的 Key 每次提交后都清掉', async () => {
  await openAssistant({}, [key('a1')], false);
  await press('添加 Key');
  await pick('OpenAI');
  await typeKey('test-only-key');
  vi.mocked(createAiKey).mockRejectedValueOnce(new Error('格式不对'));
  await saveKey();
  expect(createAiKey).toHaveBeenCalledWith({ name: 'Key 3', api_key: 'test-only-key', provider: 'openai' });
  expect(view().textContent).toContain('格式不对');
  expect(view().querySelector<HTMLInputElement>('input[data-testid="api-key"]')!.value).toBe('');

  const post = vi.spyOn(apiClient, 'post').mockResolvedValue(assistantPage({}, [key('a1'), key('d1', 'deepseek')]));
  await pick('企业智能体');
  await pick('DeepSeek');
  await typeKey('test-only-key');
  await saveKey();
  expect(post).toHaveBeenCalledWith(`${base}keys/`, { name: 'Key 1', api_key: 'test-only-key', provider: 'deepseek' });
  expect(createAiKey).toHaveBeenCalledTimes(1); // 给智能体的不会加到获客那边
});

it('只能改一边的人，添加 Key 时只有那一边可选', async () => {
  permissions.delete('ai_gateway.change_aisettings');
  await openAssistant({}, [key('a1')], false);
  await press('添加 Key');
  const names = [...view().querySelectorAll('[aria-label="给谁用"] .el-radio')].map(item => item.textContent?.trim());
  expect(names).toEqual(['企业智能体']);
  expect(wrapper.findAllComponents(RowActions)).toHaveLength(1); // 获客的 Key 看得到、动不了
});

it('换 Key 失败后重试用最新版本号', async () => {
  await open();
  await act(0, 'replace');
  const fresh = pageData();
  fresh.data.keys[0].version = '"k1-new"';
  vi.mocked(fetchAiSettings).mockResolvedValue(fresh as never);
  vi.mocked(updateAiKey).mockRejectedValueOnce(new Error('数据已被其他人修改'));
  await typeKey('test-only-key');
  await saveKey();
  expect(view().textContent).toContain('数据已被其他人修改');
  vi.mocked(updateAiKey).mockResolvedValueOnce(outreach());
  await typeKey('test-only-key');
  await saveKey();
  expect(updateAiKey).toHaveBeenLastCalledWith('k1', { api_key: 'test-only-key' }, '"k1-new"');
});

it('同一家里第一条已是首选；删除要确认后带版本号提交', async () => {
  const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
  vi.mocked(deleteAiKey).mockResolvedValue(outreach());
  await open();
  const keysOf = (index: number) => {
    const { actions } = wrapper.findAllComponents(RowActions)[index].props() as { actions: Array<{ key: string }> };
    return actions.map(item => item.key);
  };
  expect(keysOf(0)).toEqual(['test', 'balance', 'replace', 'rename', 'delete']);
  expect(keysOf(1)).toContain('primary');
  await act(1, 'delete');
  expect(deleteAiKey).not.toHaveBeenCalled();
  confirm.mockResolvedValueOnce('confirm' as never);
  await act(1, 'delete');
  expect(deleteAiKey).toHaveBeenCalledWith('k2', '"k2"');
});

it('所有 Key 一张表，写明哪家的、给谁用，正在用的有标记', async () => {
  vi.mocked(fetchAiSettings).mockResolvedValue(outreach({ write_provider: 'deepseek' }, both));
  await openAssistant({ provider: 'deepseek' }, [key('a1'), key('a2', 'deepseek')], false);
  const cells = wrapper.findAll('.el-table__body tr').map(item => item.findAll('td').slice(0, 3));
  expect(cells.map(item => item.map(cell => cell.text()))).toEqual([
    ['账号 k1正在用', 'OpenAI', '获客'], // 上网搜还在用
    ['账号 d1正在用', 'DeepSeek', '获客'],
    ['账号 a1', 'OpenAI', '企业智能体'],
    ['账号 a2正在用', 'DeepSeek', '企业智能体']
  ]);
});

it('获客写信用 DeepSeek 时能选型号和思考强度；OpenAI 的型号这时在上网搜那行改', async () => {
  vi.mocked(fetchAiSettings).mockResolvedValue(outreach({}, both));
  vi.mocked(updateAiSettings).mockResolvedValue(outreach({ write_provider: 'deepseek' }, both));
  await open();
  expect(row('获客：上网搜').text()).toContain('和写信的一样'); // 同一个设置不在两行里各改各的
  await useProvider('获客：写信', 'DeepSeek');
  expect(row('获客：写信').text()).toContain('会提醒业务员仔细看');
  await select('获客：写信的型号', 'ds-pro');
  await select('获客：写信的思考强度', 'high');
  await select('获客：上网搜的型号', 'model-b');
  await save();
  expect(vi.mocked(updateAiSettings).mock.lastCall![0]).toEqual({
    provider: 'openai',
    openai_model: 'model-b',
    openai_base_url: '',
    reasoning_effort: '',
    write_provider: 'deepseek',
    search_provider: 'openai',
    write_model: 'ds-pro',
    write_effort: 'high'
  });
});

it('上网搜换成 DeepSeek：型号和强度是定死的，写信的不跟着变', async () => {
  vi.mocked(fetchAiSettings).mockResolvedValue(outreach({}, both));
  vi.mocked(updateAiSettings).mockResolvedValue(outreach({ search_provider: 'deepseek' }, both));
  await open();
  await useProvider('获客：上网搜', 'DeepSeek');
  expect(row('获客：上网搜').text()).toContain('DeepSeek Flash（只有它能搜）');
  expect(row('获客：上网搜').text()).toContain('低（固定）');
  expect(row('获客：上网搜').text()).toContain('结果请核对出处');
  expect(row('获客：上网搜').find('.el-select').exists()).toBe(false);
  await save();
  expect(vi.mocked(updateAiSettings).mock.lastCall![0]).toMatchObject({
    write_provider: 'openai',
    search_provider: 'deepseek'
  });
});

it('先加 Key、先测 Key 都不会把没保存的选择冲掉，也不会提前生效', async () => {
  await open();
  await useProvider('获客：写信', 'DeepSeek');
  await press('添加 Key');
  await typeKey('test-only-key');
  vi.mocked(createAiKey).mockResolvedValue(outreach({}, both));
  vi.mocked(fetchAiSettings).mockResolvedValue(outreach({}, both));
  await saveKey();
  expect(chosen('获客：写信')).toBe('DeepSeek');
  expect(status('获客：写信')).toBe('还没保存');
  vi.mocked(testAiConnection).mockResolvedValue({
    ok: true,
    key_name: '账号 d1',
    model: 'm',
    latency_ms: 900,
    reply: 'hi'
  } as never);
  await act(1, 'test');
  expect(testAiConnection).toHaveBeenCalledWith('d1');
  expect(wrapper.find('[data-testid="test-result"]').text()).toContain('用的是「账号 d1」');
  expect(chosen('获客：写信')).toBe('DeepSeek');
  expect(updateAiSettings).not.toHaveBeenCalled();
});

it('出问题时才写怎么办：没有能用的 Key、都没余额、快没钱了', async () => {
  const used = { ...key('k1'), last_error_code: 'QUOTA_EXCEEDED' };
  const off = { ...key('d1', 'deepseek'), is_active: false };
  vi.mocked(fetchAiSettings).mockResolvedValue(outreach({ write_provider: 'deepseek' }, [used, off]));
  await openAssistant({ provider: 'deepseek' }, [key('a1', 'deepseek')], false);
  expect(status('获客：写信')).toBe('没有可用的 Key');
  expect(row('获客：写信').text()).toContain('在下面添加或启用一个 DeepSeek 的 Key，或者换成 OpenAI');
  expect(status('获客：上网搜')).toBe('额度用完');
  expect(row('获客：上网搜').text()).toContain('去充值，或者换成 DeepSeek');
  expect(row('企业智能体').find('[role="status"]').exists()).toBe(false); // 余额查不到，不乱报
});

it('DeepSeek 的 Key 自己带出账号余额：快没钱的标红，那一行也写明；查不到的写查不到', async () => {
  const three = [key('d1', 'deepseek'), key('d2', 'deepseek'), key('d3', 'deepseek')];
  const shown: Record<string, string> = { d1: '¥366.02', d2: '¥8.50' };
  vi.mocked(fetchAiSettings).mockResolvedValue(outreach({ write_provider: 'deepseek' }, three));
  vi.mocked(fetchAiKeyBalance).mockImplementation(async id => {
    if (!shown[id]) throw new Error('连不上');
    return shown[id];
  });
  await open();
  const cells = () => wrapper.findAll('.el-table__body tr').map(item => item.findAll('td')[3]);
  expect(cells().map(cell => cell.text())).toEqual(['¥366.02', '¥8.50', '查不到']);
  expect(cells().map(cell => cell.find('.text-danger').exists())).toEqual([false, true, false]);
  expect(status('获客：写信')).toBe('正常'); // 还有一个钱多的
  vi.mocked(fetchAiSettings).mockResolvedValue(outreach({ write_provider: 'deepseek' }, [three[1]]));
  await press('刷新');
  expect(row('获客：写信').text()).toContain('DeepSeek 只剩 ¥8.50，用完就停了');
});

it('价格、花费、余额都按人民币；OpenAI 的余额写明抄的是多少美元；次数和用量收在明细里', async () => {
  const recorded = {
    ...key('k1'),
    balance_usd: 20,
    balance_cny: 134.2,
    spent_since_balance_cny: 8.39,
    remaining_cny: 125.81
  };
  vi.mocked(fetchAiSettings).mockResolvedValue(outreach({}, [recorded]));
  await open();
  expect(wrapper.text()).toContain('约 ¥125.81');
  expect(wrapper.text()).toContain('¥0.07');
  expect(wrapper.text()).not.toContain('$');
  expect(wrapper.text()).not.toContain('调用次数');
  await press('展开明细');
  for (const text of ['调用次数', '失败', '输入', '12.0k', '输出']) expect(wrapper.text()).toContain(text);
});

it('少用的设置平时收起来，改过的写在外面；能改接口地址、假模型和智能体的连接', async () => {
  vi.mocked(fetchAiSettings).mockResolvedValue(outreach({ openai_base_url: 'https://proxy.example/v1' }));
  await openAssistant({}, [key('a1')], false);
  expect(wrapper.text()).toContain('获客的接口地址改过，企业智能体沿用获客的连接');
  expect(wrapper.text()).not.toContain('走代理时才改');
  await wrapper.find('[data-testid="rare"]').trigger('click');
  const own = wrapper.findAll('[aria-label="连接"] .el-radio').find(item => item.text() === '单独设置')!;
  await own.find('input').setValue(true);
  expect(wrapper.text()).toContain('企业智能体的 OpenAI 接口地址');
  await wrapper.find('[aria-label="获客用假模型"] input, input[aria-label="获客用假模型"]').setValue(true);
  expect(row('获客：写信').text()).toContain('假模型');
  const patch = vi.spyOn(apiClient, 'patch').mockResolvedValue(assistantPage({ own_connection: true }));
  vi.mocked(updateAiSettings).mockResolvedValue(outreach({ provider: 'fake' }));
  await save();
  expect(patch.mock.calls[0]).toEqual([
    `${base}settings/`,
    {
      provider: 'openai',
      own_connection: true,
      openai_model: 'model-a',
      openai_base_url: '',
      reasoning_effort: '',
      deepseek_model: 'ds-flash',
      deepseek_effort: 'low'
    },
    { headers: { 'If-Match': '"a-v1"' } }
  ]);
  expect(vi.mocked(updateAiSettings).mock.lastCall![0]).toMatchObject({
    provider: 'fake',
    openai_base_url: 'https://proxy.example/v1'
  });
  expect(status('获客：写信')).toBe('假模型，不花钱');
});

it('智能体换成 DeepSeek，OpenAI 那份原样留着一起提交', async () => {
  await openAssistant({}, [key('a1'), key('d1', 'deepseek')]);
  await useProvider('企业智能体', 'DeepSeek');
  await select('企业智能体的型号', 'ds-pro');
  await select('企业智能体的思考强度', 'high');
  const moved = assistantPage({ provider: 'deepseek' }, [key('d1', 'deepseek')]);
  const patch = vi.spyOn(apiClient, 'patch').mockResolvedValue(moved);
  await save();
  expect(patch.mock.calls[0][1]).toEqual({
    provider: 'deepseek',
    own_connection: false,
    openai_model: 'model-a',
    openai_base_url: '',
    reasoning_effort: '',
    deepseek_model: 'ds-pro',
    deepseek_effort: 'high'
  });
  expect(wrapper.text()).toContain('正在用');
});

it('有没保存的改动，关窗口前先问', async () => {
  await open();
  const page = wrapper.findComponent(AiModels).vm as unknown as { canClose: () => Promise<boolean> };
  expect(await page.canClose()).toBe(true);
  await useProvider('获客：写信', 'DeepSeek');
  const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
  expect(await page.canClose()).toBe(false);
  confirm.mockResolvedValueOnce('confirm' as never);
  expect(await page.canClose()).toBe(true);
});

it('有一边没读出来时，另一边照常能用', async () => {
  vi.mocked(fetchAiSettings).mockRejectedValue(new Error('连不上'));
  await openAssistant({}, [key('a1')], false);
  expect(wrapper.text()).toContain('获客的设置没有读出来：连不上');
  expect(chosen('企业智能体')).toBe('OpenAI');
});
