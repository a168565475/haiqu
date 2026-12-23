import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessage, ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  createLookalikeRun,
  createSearchRun,
  deleteSearchChannel,
  downloadSearchRun,
  fetchLeadCompany,
  fetchSearchPage,
  fetchSearchRun,
  updateSearchChannel,
  updateSearchSettings
} from '@/api/outreach';
import { mountListPage } from '@/test/list-page';
import type { useSearchChannels } from './use-search-channels';
import SearchView from './index.vue';

const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ hasPermission: (name: string) => permissions.has(name) })
}));
vi.mock('@/api/outreach', () => {
  const names = [
    'connectXfindly',
    'createLookalikeRun',
    'createSearchChannel',
    'createSearchRun',
    'deleteSearchChannel',
    'downloadSearchRun',
    'fetchLeadCompanies',
    'fetchLeadCompany',
    'fetchSearchPage',
    'fetchSearchRun',
    'refreshXfindlyAccount',
    'removeXfindlyAccount',
    'testSearchChannel',
    'updateSearchChannel',
    'updateSearchSettings',
    'updateXfindlyAccount',
    'updateXfindlyAutoLimit',
    'fetchSearchTerms'
  ];
  return {
    ...Object.fromEntries(names.map(name => [name, vi.fn()])),
    outreachErrorMessage: (error: Error) => error.message
  };
});

const settings = {
  markets: ['DE'],
  products: ['camping chair'],
  buyer_types: ['importer'],
  exclude_domains: [],
  companies_per_search: 8,
  max_markets_per_search: 3,
  auto_enabled: false,
  auto_searches_per_day: 10,
  repeat_after_days: 30,
  owner_id: null,
  updated_at: ''
};
const channel = (values: object) => ({
  id: 'auto',
  name: '自动渠道',
  kind_label: '自动搜索',
  url: '',
  is_builtin: true,
  is_enabled: true,
  automated: true,
  daily_limit: 5,
  monthly_limit: 0,
  price_per_1k: null,
  last_ok_at: null,
  last_error: '',
  state: 'READY',
  state_reason: '',
  usage: { today: 2, month: 9, month_cost_usd: '1.2' },
  companies: 3,
  companies_good: 1,
  version: 'v-auto',
  credential_fields: [],
  has_credentials: false,
  oauth: false,
  accounts: [],
  auto_limits: [],
  ...values
});
const runRow = {
  id: 'r1',
  kind: 'COMBO',
  seeds: [],
  status: 'DONE',
  status_label: '完成',
  trigger_label: '手动',
  market: 'DE',
  product: 'camping/chair',
  buyer_type: '',
  requested_by_name: '业务员甲',
  created_at: '2026-12-01T01:00:00Z',
  search_calls: 3,
  cost_usd: '0.1',
  counts: { found: 10, CREATED: 8 },
  error: '',
  notes: '',
  search_terms: {}
};
const page = (values: object = {}, etag = 'e1') =>
  ({
    data: {
      settings,
      channels: [channel({})],
      runs: [runRow],
      next_auto: {},
      options: {
        owners: [],
        countries: [{ value: 'DE', en: 'Germany', zh: '德国' }],
        products: [],
        buyer_types: [],
        lookalike_dimensions: [{ value: 'product', label: '产品' }],
        lookalike_default: ['product']
      },
      ...values
    },
    etag
  }) as never;

let wrapper: VueWrapper;
const allowAll = () =>
  ['view_searchsettings', 'change_searchsettings', 'add_searchrun'].forEach(name =>
    permissions.add(`outreach.${name}`)
  );
const open = async (url = '/list') => {
  const result = await mountListPage(SearchView, url, ['outreach-companies']);
  wrapper = result.wrapper;
  return result;
};
const dialog = (title: string) => document.body.querySelector<HTMLElement>(`[role="dialog"][aria-label^="${title}"]`)!;
const shown = (title: string) => {
  const overlay = dialog(title)?.closest<HTMLElement>('.app-window-overlay');
  return Boolean(overlay) && overlay!.style.display !== 'none';
};
async function click(text: string, scope: ParentNode = document.body) {
  const found = [...scope.querySelectorAll('button')].find(item => item.textContent?.trim() === text);
  if (!found) throw new Error(`没有找到按钮：${text}`);
  found.click();
  await flushPromises();
}
/** 渠道设置里的各种渠道，直接取窗口拿到的同一份状态 */
const channelState = () =>
  wrapper.findComponent({ name: 'ChannelFormDialog' }).props('channels') as ReturnType<typeof useSearchChannels>;

beforeEach(() => {
  vi.clearAllMocks();
  permissions.clear();
  vi.mocked(fetchSearchPage).mockResolvedValue(page());
});
afterEach(() => {
  wrapper.unmount();
  vi.useRealTimers();
});

describe('全球猎手', () => {
  it('没有查看权限时不请求数据；只有查看权限时没有搜索和渠道按钮', async () => {
    await open();
    expect(fetchSearchPage).not.toHaveBeenCalled();
    wrapper.unmount();
    permissions.add('outreach.view_searchsettings');
    await open();
    const labels = wrapper.findAll('button').map(item => item.text());
    expect(labels).toContain('搜索设置');
    for (const name of ['搜索', '找同类', '渠道']) expect(labels).not.toContain(name);
  });

  it('搜索渠道没就绪时不能搜索，并说明原因', async () => {
    allowAll();
    vi.mocked(fetchSearchPage).mockResolvedValue(
      page({ channels: [channel({ state: 'LIMIT', state_reason: '今天次数用完' })] })
    );
    await open();
    const search = wrapper.findAll('button').find(item => item.text() === '搜索')!;
    expect(search.attributes()).toMatchObject({ disabled: '', title: '今天次数用完' });
  });

  it('从每周简报带条件进来：打开搜索窗口并填好，提交后关闭并去掉参数', async () => {
    allowAll();
    vi.mocked(createSearchRun).mockResolvedValue([]);
    const { router } = await open('/list?market=DE&product=camping chair, tent&buyer_type=importer');
    expect(shown('搜索')).toBe(true);
    await click('开始搜索');
    expect(createSearchRun).toHaveBeenCalledWith({
      markets: ['DE'],
      products: ['camping chair', 'tent'],
      buyer_types: ['importer'],
      count: 8
    });
    expect(fetchSearchPage).toHaveBeenCalledTimes(2);
    expect(shown('搜索')).toBe(false);
    expect(router.currentRoute.value.query).toEqual({});
  });

  it('没选国家和品类不提交；提交失败的原因留在窗口里', async () => {
    allowAll();
    const warning = vi.spyOn(ElMessage, 'warning');
    await open();
    await click('搜索');
    await click('开始搜索');
    expect(warning).toHaveBeenCalledWith('请选国家和品类');
    expect(createSearchRun).not.toHaveBeenCalled();
    wrapper.unmount();
    vi.mocked(createSearchRun).mockRejectedValue(new Error('今天的次数用完了'));
    await open('/list?market=DE&product=tent');
    await click('开始搜索');
    expect(dialog('搜索').querySelector('.el-alert')?.textContent).toContain('今天的次数用完了');
  });

  it('页面已经打开时，再从客户详情点“找同类”也能带上参考公司', async () => {
    allowAll();
    vi.mocked(fetchLeadCompany).mockResolvedValue({ id: 'c1', name: '虚构公司', country_code: 'DE' } as never);
    vi.mocked(createLookalikeRun).mockResolvedValue({} as never);
    const { router } = await open();
    await router.push('/list?similar=c1');
    await flushPromises();
    await click('开始搜索', dialog('找同类'));
    expect(createLookalikeRun).toHaveBeenCalledWith({ seed_ids: ['c1'], market: undefined, dimensions: ['product'] });
    expect(router.currentRoute.value.query).toEqual({});
  });

  it('有搜索在跑时每 5 秒刷新，跑完停止', async () => {
    allowAll();
    vi.mocked(fetchSearchPage).mockResolvedValueOnce(page({ runs: [{ ...runRow, status: 'RUNNING' }] }));
    vi.useFakeTimers();
    await open();
    await vi.advanceTimersByTimeAsync(5000);
    expect(fetchSearchPage).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(fetchSearchPage).toHaveBeenCalledTimes(2);
  });

  it('搜索设置：没改不能保存，改了带版本号提交；失败后重新读取并在窗口里说明', async () => {
    allowAll();
    vi.mocked(updateSearchSettings).mockRejectedValueOnce(new Error('数据已被其他人修改，请刷新后重试。'));
    vi.mocked(updateSearchSettings).mockResolvedValue(page({}, 'e2'));
    await open();
    await click('搜索设置');
    const box = dialog('搜索设置');
    const save = [...box.querySelectorAll('button')].find(item => item.textContent?.trim() === '保存')!;
    expect(save.disabled).toBe(true);
    const toggle = async () => {
      box.querySelector<HTMLInputElement>('.el-switch input')!.click();
      await flushPromises();
    };
    await toggle();
    await click('保存', box);
    expect(vi.mocked(updateSearchSettings).mock.calls[0]).toEqual([
      expect.objectContaining({ auto_enabled: true, markets: ['DE'] }),
      'e1'
    ]);
    expect(box.querySelector('.el-alert')?.textContent).toContain('数据已被其他人修改');
    expect(fetchSearchPage).toHaveBeenCalledTimes(2);
    await toggle();
    await click('保存', box);
    expect(shown('搜索设置')).toBe(false);
  });

  it('停用渠道带该渠道的版本号', async () => {
    allowAll();
    vi.mocked(updateSearchChannel).mockResolvedValue(page());
    await open();
    await click('渠道');
    dialog('渠道').querySelector<HTMLInputElement>('.el-switch input')!.click();
    await flushPromises();
    expect(updateSearchChannel).toHaveBeenCalledWith('auto', { is_enabled: false }, 'v-auto');
  });

  it.each([
    ['自动搜索', {}, { daily_limit: 5, monthly_limit: 0, price_per_1k: null }],
    ['内置网址', { automated: false, url: 'https://a.test ' }, { url: 'https://a.test' }],
    ['自加网址', { automated: false, is_builtin: false, name: '展会 ' }, { url: '', name: '展会' }],
    ['XFindly', { oauth: true }, { daily_limit: 5, monthly_limit: 0 }],
    ['已存密钥', { credential_fields: ['api_key'], has_credentials: true }, { daily_limit: 5, monthly_limit: 0 }]
  ])('保存%s渠道只提交它自己的字段', async (_name, values, payload) => {
    allowAll();
    vi.mocked(updateSearchChannel).mockResolvedValue(page());
    await open();
    channelState().openChannel(channel(values) as never);
    await channelState().saveChannel();
    expect(updateSearchChannel).toHaveBeenCalledWith('auto', payload, 'v-auto');
  });

  it('第一次设置密钥必须填全', async () => {
    allowAll();
    const warning = vi.spyOn(ElMessage, 'warning');
    vi.mocked(updateSearchChannel).mockResolvedValue(page());
    await open();
    const state = channelState();
    state.openChannel(channel({ credential_fields: ['client_id', 'client_secret'] }) as never);
    state.credentialForm.value.client_id = ' test-id ';
    await state.saveChannel();
    expect(warning).toHaveBeenCalledWith('请把密钥填全');
    expect(updateSearchChannel).not.toHaveBeenCalled();
    state.credentialForm.value.client_secret = 'test-secret';
    await state.saveChannel();
    expect(vi.mocked(updateSearchChannel).mock.calls[0][1]).toEqual({
      daily_limit: 5,
      monthly_limit: 0,
      credentials: { client_id: 'test-id', client_secret: 'test-secret' }
    });
  });

  it('删除渠道要确认', async () => {
    allowAll();
    vi.mocked(deleteSearchChannel).mockResolvedValue(page());
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    await open();
    const target = channel({ is_builtin: false }) as never;
    await channelState().removeChannel(target);
    expect(deleteSearchChannel).not.toHaveBeenCalled();
    confirm.mockResolvedValueOnce('confirm' as never);
    await channelState().removeChannel(target);
    expect(deleteSearchChannel).toHaveBeenCalledWith('auto');
  });

  it('XFindly 授权完跳回：提示结果并打开渠道设置，关掉渠道窗口后去掉参数', async () => {
    allowAll();
    const success = vi.spyOn(ElMessage, 'success');
    vi.mocked(fetchSearchPage).mockResolvedValue(page({ channels: [channel({ oauth: true, name: 'XFindly' })] }));
    const { router } = await open('/list?xfindly=ok&account=demo');
    expect(success).toHaveBeenCalledWith('已连接 XFindly 账号：demo');
    expect(shown('渠道设置：XFindly')).toBe(true);
    dialog('渠道').querySelector<HTMLButtonElement>('[aria-label="关闭"]')!.click();
    await flushPromises();
    expect(router.currentRoute.value.query).toEqual({});
  });

  it('查看和下载搜索结果；文件名去掉不能用的字符', async () => {
    allowAll();
    vi.mocked(fetchSearchRun).mockResolvedValue({ ...runRow, candidates: [] } as never);
    await open();
    await click('查看');
    expect(fetchSearchRun).toHaveBeenCalledWith('r1');
    await click('下载 Excel');
    expect(downloadSearchRun).toHaveBeenCalledWith('r1', '搜索结果 DE · campingchair 2026-12-01.xlsx');
  });
});
