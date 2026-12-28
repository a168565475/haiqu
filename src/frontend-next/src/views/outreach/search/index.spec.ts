import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessage, ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  createGuidedRun,
  createLookalikeRun,
  createSearchRun,
  deleteSearchChannel,
  downloadSearchRun,
  fetchLeadCompany,
  fetchSearchPage,
  fetchSearchRun,
  markLeadUnfit,
  readGuidedSentence,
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
    'createGuidedRun',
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
    'fetchSearchTerms',
    'markLeadUnfit',
    'readGuidedSentence'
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
  research_daily_limit: 10,
  research_auto_enabled: true,
  research_auto_daily_limit: 20,
  active_customers: [],
  owner_id: null,
  guided_presets: [
    {
      id: 'importer',
      name: '进口批发商',
      products: ['camping cot'],
      buyer_types: ['importer'],
      size: 'ANY',
      pains: ['SEASON_SHORT'],
      directions: ['WAREHOUSE', 'IMPORT']
    },
    {
      id: 'brand',
      name: '户外品牌',
      products: ['camping chair'],
      buyer_types: ['outdoor brand'],
      size: 'SMALL',
      pains: [],
      directions: ['BRAND_LIST']
    }
  ],
  updated_at: ''
};
const guided = {
  directions: [
    { value: 'WAREHOUSE', label: '仓库型批发商' },
    { value: 'IMPORT', label: '进口批发商' },
    { value: 'BRAND_LIST', label: '品牌榜单' }
  ],
  sizes: [
    { value: 'ANY', label: '不限' },
    { value: 'SMALL', label: '10～50 人' }
  ],
  pains: [{ value: 'SEASON_SHORT', label: '旺季交付不足', group: '进口批发商' }],
  conditions: [{ label: '交期', text: '约 45 天' }],
  last: null as object | null,
  cost_rates_cny: { per_run: 0.25, per_company: 0.03 },
  max_per_country: 100,
  max_total: 200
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
  usage: { today: 2, month: 9, month_cost_cny: '1.2' },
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
  direction_label: '',
  instruction: '',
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
  cost_cny: '0.1',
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
      guided,
      options: {
        owners: [],
        countries: [{ value: 'DE', en: 'Germany', zh: '德国' }],
        products: [],
        buyer_types: [],
        lookalike_dimensions: [{ value: 'product', label: '产品' }],
        lookalike_default: ['product'],
        unfit_reasons: [{ value: 'PEER', label: '同行工厂' }]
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

  it('搜索设置里可以关掉 A 级客户的自动背调', async () => {
    allowAll();
    vi.mocked(updateSearchSettings).mockResolvedValue(page({}, 'e2'));
    await open();
    await click('搜索设置');
    const box = dialog('搜索设置');
    const limit = () => box.querySelector<HTMLInputElement>('input[aria-label="自动背调每天最多几家"]')!;
    expect([limit().value, limit().disabled]).toEqual(['20', false]);
    box.querySelector<HTMLElement>('[aria-label="自动背调新的 A 级客户"]')!.click();
    await flushPromises();
    expect(limit().disabled).toBe(true);
    await click('保存', box);
    expect(vi.mocked(updateSearchSettings).mock.calls[0][0]).toMatchObject({
      research_auto_enabled: false,
      research_auto_daily_limit: 20
    });
  });

  describe('指令搜索', () => {
    const last = {
      preset: 'brand',
      markets: ['DE'],
      products: ['tent'],
      buyer_types: [],
      size: 'SMALL',
      pains: [],
      directions: ['BRAND_LIST'],
      note: '有展厅',
      count: 50
    };
    const box = () => dialog('搜索');
    async function openGuided(values: object = {}) {
      allowAll();
      vi.mocked(fetchSearchPage).mockResolvedValue(page(values));
      vi.mocked(createGuidedRun).mockResolvedValue([]);
      await open();
      await click('搜索');
      box().querySelector<HTMLElement>('#tab-guided')!.click();
      await flushPromises();
    }
    async function choose(name: string) {
      const radio = [...box().querySelectorAll('.el-radio-button')].find(item => item.textContent?.trim() === name)!;
      radio.querySelector('input')!.click();
      await flushPromises();
    }

    it('打开先是普通搜索；第一次用选中第一套，没选国家标红不提交', async () => {
      allowAll();
      await open();
      await click('搜索');
      expect(box().querySelector('.el-tabs__item.is-active')?.textContent).toBe('普通搜索');
      expect(box().querySelector('.guided-form')).toBeNull();
      wrapper.unmount();
      await openGuided();
      expect(box().querySelector('.el-radio-button.is-active')?.textContent?.trim()).toBe('进口批发商');
      expect(box().textContent).toContain('约 45 天');
      expect(box().querySelector('.is-missing')).toBeNull();
      await click('开始搜索', box());
      expect(box().querySelectorAll('.is-missing')).toHaveLength(1);
      expect(createGuidedRun).not.toHaveBeenCalled();
    });

    it('带出上次的选择；换一套时国家、数量、补充保留', async () => {
      await openGuided({ guided: { ...guided, last } });
      // 50 家、每次最多 8 家 → 7 次：7 × 0.25 + 50 × 0.03
      expect(box().textContent).toContain('预计 ¥3.25');
      await click('开始搜索', box());
      expect(createGuidedRun).toHaveBeenLastCalledWith(last);
      expect(shown('搜索')).toBe(false);
      await click('搜索');
      box().querySelector<HTMLElement>('#tab-guided')!.click();
      await flushPromises();
      await choose('进口批发商');
      await click('开始搜索', box());
      expect(createGuidedRun).toHaveBeenLastCalledWith({
        preset: 'importer',
        markets: ['DE'],
        products: ['camping cot'],
        buyer_types: ['importer'],
        size: 'ANY',
        pains: ['SEASON_SHORT'],
        directions: ['WAREHOUSE', 'IMPORT'],
        note: '有展厅',
        count: 50
      });
    });

    it('上次用的那套已经删掉：内容照旧，不选中任何一套', async () => {
      await openGuided({ guided: { ...guided, last: { ...last, preset: 'gone' } } });
      expect(box().querySelector('.el-radio-button.is-active')).toBeNull();
      await click('开始搜索', box());
      expect(createGuidedRun).toHaveBeenLastCalledWith({ ...last, preset: '' });
    });

    it('提交失败的原因留在窗口里', async () => {
      await openGuided({ guided: { ...guided, last } });
      vi.mocked(createGuidedRun).mockRejectedValue(new Error('一次最多找 200 家'));
      await click('开始搜索', box());
      expect(shown('搜索')).toBe(true);
      expect(box().querySelector('.el-alert')?.textContent).toContain('一次最多找 200 家');
    });

    async function say(text: string) {
      if (!box().querySelector('[aria-label="自己写一句"]')) await click('自己写一句', box());
      const input = box().querySelector<HTMLInputElement>('[aria-label="自己写一句"]')!;
      input.value = text;
      input.dispatchEvent(new Event('input'));
      await flushPromises();
      await click('填进下面', box());
    }

    it('自己写一句：填进表单但不开始搜，没说到的保留；换了客户就带出对应那套', async () => {
      await openGuided({ guided: { ...guided, last: { ...last, preset: 'importer', directions: ['IMPORT'] } } });
      vi.mocked(readGuidedSentence).mockResolvedValue({
        markets: ['DE'],
        products: ['folding chair'],
        buyer_types: ['camping brand'],
        preset: 'brand',
        count: 20
      });
      await say('帮我找 20 家德国的折叠椅品牌商');
      expect(readGuidedSentence).toHaveBeenCalledWith('帮我找 20 家德国的折叠椅品牌商');
      expect(createGuidedRun).not.toHaveBeenCalled();
      expect(box().querySelector('.is-missing')).toBeNull();
      await click('开始搜索', box());
      expect(createGuidedRun).toHaveBeenLastCalledWith({
        preset: 'brand',
        markets: ['DE'],
        products: ['folding chair'],
        buyer_types: ['camping brand'],
        size: 'SMALL',
        pains: [],
        directions: ['BRAND_LIST'],
        note: '有展厅',
        count: 20
      });
    });

    it('自己写一句没说国家：国家清空标红，不能搜；认不了时说明原因', async () => {
      await openGuided({ guided: { ...guided, last } });
      vi.mocked(readGuidedSentence).mockResolvedValue({ markets: [], products: ['tent'] });
      await say('找帐篷客户');
      expect(box().querySelectorAll('.is-missing')).toHaveLength(1);
      await click('开始搜索', box());
      expect(createGuidedRun).not.toHaveBeenCalled();
      vi.mocked(readGuidedSentence).mockRejectedValue(new Error('AI 调用失败'));
      await say('找帐篷客户');
      expect(box().querySelector('.el-alert')?.textContent).toContain('AI 调用失败');
    });

    it('改现成指令：缺必填不能保存；保存只提交现成指令', async () => {
      allowAll();
      const warning = vi.spyOn(ElMessage, 'warning');
      vi.mocked(updateSearchSettings).mockResolvedValue(page({}, 'e2'));
      await open();
      await click('搜索设置');
      await click('现成指令', dialog('搜索设置'));
      const editor = dialog('现成指令');
      await click('新增', editor);
      await click('保存', editor);
      expect(warning).toHaveBeenCalledWith('请填名称、主推品类和搜索方向');
      expect(updateSearchSettings).not.toHaveBeenCalled();
      await click('删除这套', editor);
      await click('删除这套', editor);
      await click('保存', editor);
      expect(updateSearchSettings).toHaveBeenCalledWith({ guided_presets: [settings.guided_presets[0]] }, 'e1');
      expect(shown('现成指令')).toBe(false);
    });

    it('结果里显示指令、方向和出处', async () => {
      allowAll();
      const row = {
        ...runRow,
        kind: 'GUIDED',
        direction_label: '品牌榜单',
        instruction: '帮我找 5 家德国的户外品牌。'
      };
      vi.mocked(fetchSearchPage).mockResolvedValue(page({ runs: [row] }));
      const proof = { found: { text: '2026 年榜单第 3 名', url: 'https://list.test/a' } };
      const candidate = { id: 'k1', name: '虚构品牌', products: [], result: 'CREATED', result_label: '已入库', proof };
      vi.mocked(fetchSearchRun).mockResolvedValue({ ...row, candidates: [candidate] } as never);
      await open();
      expect(wrapper.text()).toContain('指令搜索');
      expect(wrapper.text()).toContain('品牌榜单');
      await click('查看');
      const result = dialog('搜索结果');
      expect(result.textContent).toContain('帮我找 5 家德国的户外品牌。');
      expect(result.textContent).toContain('2026 年榜单第 3 名');
      expect(result.querySelector<HTMLAnchorElement>('a[href="https://list.test/a"]')?.textContent?.trim()).toBe(
        '网页'
      );
    });
  });

  it('搜索结果里可以直接标不合适；没有权限、别人负责的不出按钮', async () => {
    allowAll();
    const rows = [
      { id: 'k1', name: '虚构工厂', company_id: 'c1', company_unfit: '' },
      { id: 'k2', name: '别人的客户', company_id: null, company_unfit: '' },
      { id: 'k3', name: '标过的', company_id: 'c3', company_unfit: '规模太小' }
    ].map(item => ({ ...item, products: [], result: 'CREATED', result_label: '已入库', proof: {} }));
    vi.mocked(fetchSearchRun).mockImplementation(
      async () => ({ ...runRow, candidates: rows.map(item => ({ ...item })) }) as never
    );
    vi.mocked(markLeadUnfit).mockResolvedValue({ unfit_reason_label: '同行工厂' } as never);
    const marks = () =>
      [...dialog('搜索结果').querySelectorAll('button')].filter(item => item.textContent?.trim() === '不合适');
    await open();
    await click('查看');
    expect(marks()).toHaveLength(0);
    wrapper.unmount();
    permissions.add('outreach.change_leadcompany');
    await open();
    await click('查看');
    expect(marks()).toHaveLength(1);
    expect(dialog('搜索结果').textContent).toContain('规模太小');
    marks()[0].click();
    await flushPromises();
    dialog('不合适').querySelector<HTMLInputElement>('.el-radio input')!.click();
    await flushPromises();
    await click('确定', dialog('不合适'));
    expect(markLeadUnfit).toHaveBeenCalledWith('c1', 'PEER', '');
    expect(marks()).toHaveLength(0);
    expect(dialog('搜索结果').textContent).toContain('同行工厂');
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
      box.querySelector<HTMLInputElement>('input[aria-label="开启自动搜索"]')!.click();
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
