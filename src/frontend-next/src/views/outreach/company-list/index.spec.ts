import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessage, ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  createLeadCompany,
  fetchLeadCompanies,
  fetchLeadCompany,
  fetchResearchCard,
  leadBulkAction,
  markLeadUnfit,
  queueSequence,
  resendToAnother,
  restoreLead,
  setLeadGrade,
  startResearchCard,
  verifyLeadCompany
} from '@/api/outreach';
import { mountListPage } from '@/test/list-page';
import CompanyList from './index.vue';

const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { employee: { id: 7 } }, hasPermission: (name: string) => permissions.has(name) })
}));
vi.mock('@/api/outreach', () => ({
  fetchLeadCompanies: vi.fn(),
  fetchLeadCompany: vi.fn(),
  fetchLeadCompanyOptions: vi.fn(async () => ({
    company_types: [],
    grades: [{ value: 'A', label: 'A 级' }],
    statuses: [],
    unfit_reasons: [
      { value: 'PEER', label: '同行工厂' },
      { value: 'OTHER', label: '其他' }
    ],
    verify_statuses: [],
    letter_stages: [],
    owners: [{ value: '7', label: '业务员甲' }],
    source_channels: [],
    search_methods: [{ value: 'GUIDED', label: '指令搜索' }],
    contact_finders: [{ code: 'x', name: '渠道甲' }]
  })),
  createLeadCompany: vi.fn(),
  fetchResearchCard: vi.fn(),
  startResearchCard: vi.fn(),
  queueSequence: vi.fn(),
  resendToAnother: vi.fn(),
  leadBulkAction: vi.fn(),
  markLeadUnfit: vi.fn(),
  restoreLead: vi.fn(),
  setLeadGrade: vi.fn(),
  verifyLeadCompany: vi.fn(),
  outreachErrorMessage: (error: Error) => error.message
}));
vi.mock('../InboundHistory.vue', () => ({ default: { render: () => null } }));
vi.mock('./modules/import-dialog.vue', () => ({ default: { name: 'ImportDialog', render: () => null } }));
vi.mock('./modules/contact-finder-dialog.vue', () => ({ default: { render: () => null } }));

const all = ['view_leadcompany', 'add_leadcompany', 'change_leadcompany', 'add_sequence', 'add_searchrun'];
const allow = (...names: string[]) => names.forEach(name => permissions.add(`outreach.${name}`));

const row = {
  id: 'c1',
  name: 'Sample Outdoor GmbH',
  website_domain: 'sample.test',
  website_url: 'sample.test',
  country_code: 'DE',
  company_type_label: '进口商',
  grade: 'A',
  grade_label: 'A 级',
  grade_source: 'RULE',
  status: 'NEW',
  status_label: '新线索',
  unfit_reason_label: '',
  unfit_note: '',
  owner: null,
  contact_count: 1,
  created_at: '2026-12-01T01:00:00Z',
  score: 80,
  score_max: 90,
  verify_status: 'DONE',
  verify_status_label: '已核验',
  verify_error: '',
  letter_stage: '',
  letter_stage_label: '',
  letter_error: null,
  resend_contact: null,
  contact_form_url: '',
  source_channel_name: '',
  search_method: 'GUIDED',
  search_method_label: '指令搜索',
  search_direction_label: '品牌榜单'
};
const contact = {
  id: 'p1',
  full_name: '示例联系人',
  title: 'Buyer',
  email: 'buyer@sample.test',
  email_status: 'VALID',
  email_status_label: '能收信',
  email_check_detail: '',
  is_generic_email: false,
  sequence: null,
  generate_status: '',
  generate_error: ''
};
const detail = {
  ...row,
  notes: '',
  grade_reason: '',
  verify_result: {},
  product_categories: [],
  social_links: {},
  contacts: [contact]
};

const research = {
  card: null as object | null,
  running: '',
  auto_waiting: false,
  error: '',
  blocked_reason: '',
  material: [{ label: '差评', text: '座布接缝撕裂', url: 'https://review.test/a' }],
  extra: null
};
const researchCard = {
  id: 'k1',
  verdict: 'HOLD',
  verdict_label: '先放一放',
  reason_zh: '母公司是虚构集团',
  checks: [
    { key: 'fits', label: '产品对口', answer: 'yes', why_zh: '常年卖折叠椅', ids: ['E1'] },
    { key: 'independent', label: '独立经营', answer: 'no', why_zh: '母公司是虚构集团', ids: ['F1', 'F2'] }
  ],
  watch_zh: '母公司是虚构集团',
  timing: [],
  topics: [{ fact_zh: '座布接缝撕裂', offer_zh: '可以讲车缝加强', ids: ['E1'] }],
  products: ['折叠椅'],
  next_steps: ['先问主管'],
  findings: [],
  searched: {
    owner: true,
    sourcing: true,
    scale: true,
    insolvency: true,
    lawsuits: true,
    complaints: false,
    growth: true
  },
  refs: {
    E1: { label: '海关', url: '' },
    F1: { label: '网页', url: 'https://a.test/1' },
    F2: { label: '网页', url: 'https://a.test/1' }
  },
  finished_at: '2026-12-24T01:00:00Z',
  auto: false,
  requested_by_name: '业务员甲'
};
const researchBox = () => document.body.querySelector('[aria-label="背调"]')!;

let wrapper: VueWrapper;
const open = async (url = '/list') => {
  const page = await mountListPage(CompanyList, url, [
    'outreach-search',
    'outreach-assistant',
    'outreach-sequence-review'
  ]);
  wrapper = page.wrapper;
  return page;
};
const buttons = (text: string) =>
  [...document.body.querySelectorAll('button')].filter(item => item.textContent?.trim() === text);
async function click(text: string) {
  const found = buttons(text).at(-1);
  if (!found) throw new Error(`没有找到按钮：${text}`);
  found.click();
  await flushPromises();
}
async function selectRow() {
  await wrapper.find('tbody .el-checkbox input').setValue(true);
  await flushPromises();
}

beforeEach(() => {
  vi.clearAllMocks();
  permissions.clear();
  vi.mocked(fetchLeadCompanies).mockImplementation(
    async () => ({ data: [row], meta: { total: 1, total_pages: 1 } }) as never
  );
  vi.mocked(fetchLeadCompany).mockResolvedValue(detail as never);
  vi.mocked(fetchResearchCard).mockResolvedValue(research as never);
});
afterEach(() => {
  wrapper.unmount();
  vi.useRealTimers();
});

describe('获客客户列表', () => {
  it('没有查看权限时不请求数据', async () => {
    await open();
    expect(wrapper.text()).toContain('当前账号无权查看客户');
    expect(fetchLeadCompanies).not.toHaveBeenCalled();
  });

  it('工作台带来的条件原样传给接口，空条件不传；关掉标签后去掉该条件', async () => {
    allow('view_leadcompany');
    await open('/list?grade=A,B&developed=false&ordering=score');
    expect(fetchLeadCompanies).toHaveBeenLastCalledWith({
      page: 1,
      page_size: 50,
      grade: 'A,B',
      developed: 'false',
      ordering: 'score'
    });
    await wrapper.find('.el-tag__close').trigger('click');
    await flushPromises();
    expect(vi.mocked(fetchLeadCompanies).mock.lastCall?.[0]).not.toHaveProperty('developed');
  });

  it('显示搜索方式和方向，可以按搜索方式筛选', async () => {
    allow('view_leadcompany');
    await open('/list?search_method=GUIDED');
    expect(fetchLeadCompanies).toHaveBeenLastCalledWith({ page: 1, page_size: 50, search_method: 'GUIDED' });
    expect(wrapper.find('tbody').text()).toContain('指令搜索');
    expect(wrapper.find('tbody').text()).toContain('品牌榜单');
  });

  it('没发成的可以换人重发，先确认写给谁；没有能换的人就不出按钮', async () => {
    allow('view_leadcompany', 'add_sequence');
    const failed = { ...row, letter_stage: 'UNDELIVERED', letter_stage_label: '没发成', letter_error: '第 1 封没发成' };
    const person = { id: 'p2', full_name: 'Bo', title: 'Buyer', email: 'bo@sample.test' };
    vi.mocked(fetchLeadCompanies).mockResolvedValue({ data: [failed], meta: { total: 1, total_pages: 1 } } as never);
    await open();
    expect(wrapper.find('tbody').text()).toContain('没发成');
    expect(buttons('换人重发')).toHaveLength(0);
    wrapper.unmount();
    vi.mocked(fetchLeadCompanies).mockResolvedValue({
      data: [{ ...failed, resend_contact: person }],
      meta: { total: 1, total_pages: 1 }
    } as never);
    await open();
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    await click('换人重发');
    expect(confirm.mock.lastCall?.[0]).toBe('Bo，Buyer，bo@sample.test');
    expect(resendToAnother).not.toHaveBeenCalled();
    confirm.mockResolvedValueOnce('confirm' as never);
    vi.mocked(resendToAnother).mockResolvedValue('已排队');
    await click('换人重发');
    expect(resendToAnother).toHaveBeenCalledWith('c1');
  });

  it('读取失败显示原因，可以重新加载', async () => {
    allow('view_leadcompany');
    vi.mocked(fetchLeadCompanies).mockRejectedValueOnce(new Error('服务暂时不可用'));
    await open();
    expect(wrapper.text()).toContain('服务暂时不可用');
    await click('重新加载');
    expect(wrapper.text()).toContain('Sample Outdoor GmbH');
  });

  it('按钮按权限出现', async () => {
    allow('view_leadcompany');
    await open('/list?open=c1');
    await selectRow();
    const names = [
      '新建客户',
      '导入名单',
      '重新核验',
      '改负责人',
      '生成开发信',
      '人工定级',
      '找同类',
      '接着问 AI',
      '开始背调'
    ];
    expect(names.filter(name => buttons(name).length)).toEqual([]);
    wrapper.unmount();
    allow(...all, 'add_assistantthread');
    await open('/list?open=c1');
    await selectRow();
    expect(names.filter(name => !buttons(name).length)).toEqual([]);
  });

  describe('背调卡', () => {
    it('没背调过也能看到以前查到的资料；开始后每 4 秒刷新，出卡后停止', async () => {
      allow(...all);
      await open('/list?open=c1');
      expect(researchBox().textContent).toContain('查到的资料：差评 1');
      vi.useFakeTimers();
      vi.mocked(startResearchCard).mockResolvedValue({ ...research, running: '搜索中' } as never);
      vi.mocked(fetchResearchCard).mockResolvedValue({ ...research, card: researchCard } as never);
      await click('开始背调');
      expect(startResearchCard).toHaveBeenCalledWith('c1', false);
      expect(buttons('搜索中')).toHaveLength(1);
      await vi.advanceTimersByTimeAsync(4000);
      expect(researchBox().textContent).toContain('先放一放');
      await vi.advanceTimersByTimeAsync(12_000);
      expect(fetchResearchCard).toHaveBeenCalledTimes(2);
    });

    it('卡片显示结论、核对项和出处；没查到风险写“没查到记录”，没查过的不写', async () => {
      allow(...all);
      vi.mocked(fetchResearchCard).mockResolvedValue({ ...research, card: researchCard } as never);
      await open('/list?open=c1');
      const text = researchBox().textContent!;
      for (const part of [
        '母公司是虚构集团',
        '座布接缝撕裂',
        '可以讲车缝加强',
        '先问主管',
        '破产停业、诉讼：没查到记录'
      ])
        expect(text).toContain(part);
      expect(text).not.toContain('欠款投诉');
      // 同一个网页只列一次
      expect(researchBox().querySelectorAll('a[href="https://a.test/1"]')).toHaveLength(1);
      vi.mocked(startResearchCard).mockResolvedValue({ ...research, running: '排队中' } as never);
      const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
      await click('重新背调');
      expect(startResearchCard).not.toHaveBeenCalled();
      confirm.mockResolvedValueOnce('confirm' as never);
      await click('重新背调');
      expect(startResearchCard).toHaveBeenCalledWith('c1', true);
    });

    it('自动排着的写出来，业务员照样可以自己点；自动查的卡标“自动”', async () => {
      allow(...all);
      vi.mocked(fetchResearchCard).mockResolvedValue({ ...research, auto_waiting: true } as never);
      vi.mocked(startResearchCard).mockResolvedValue({ ...research, running: '排队中' } as never);
      await open('/list?open=c1');
      expect(researchBox().textContent).toContain('已排自动背调');
      await click('开始背调');
      expect(startResearchCard).toHaveBeenCalledWith('c1', false);
      expect(researchBox().textContent).not.toContain('已排自动背调');
      wrapper.unmount();
      const card = { ...researchCard, auto: true, requested_by_name: '' };
      vi.mocked(fetchResearchCard).mockResolvedValue({ ...research, card } as never);
      await open('/list?open=c1');
      expect(researchBox().textContent).toContain('· 自动');
    });

    it('不能背调时按钮不可点并说明原因；失败原因显示出来', async () => {
      allow(...all);
      const values = { blocked_reason: '今天的 10 家已经用完。', error: '背调没做成：额度用完' };
      vi.mocked(fetchResearchCard).mockResolvedValue({ ...research, ...values } as never);
      await open('/list?open=c1');
      const [button] = buttons('开始背调') as HTMLButtonElement[];
      expect([button.disabled, button.title]).toEqual([true, '今天的 10 家已经用完。']);
      expect(researchBox().textContent).toContain('背调没做成：额度用完');
    });
  });

  it('批量生成开发信要先确认，取消不提交', async () => {
    allow(...all);
    vi.mocked(leadBulkAction).mockResolvedValue({ count: 1, message: '已排队 1 家' } as never);
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    await open();
    await selectRow();
    await click('生成开发信');
    expect(leadBulkAction).not.toHaveBeenCalled();
    confirm.mockResolvedValueOnce('confirm' as never);
    await click('生成开发信');
    expect(confirm).toHaveBeenLastCalledWith(
      '给选中的 1 家公司的联系人生成开发信？',
      '批量生成开发信',
      expect.anything()
    );
    expect(leadBulkAction).toHaveBeenCalledWith(['c1'], 'generate', undefined);
    expect(fetchLeadCompanies).toHaveBeenCalledTimes(2);
    expect(wrapper.find('[data-testid="selected-count"]').exists()).toBe(false);
  });

  it('改负责人不选人就是清空；失败原因留在窗口里', async () => {
    allow(...all);
    vi.mocked(leadBulkAction).mockRejectedValueOnce(new Error('没有权限改这家'));
    await open();
    await selectRow();
    await click('改负责人');
    await click('保存（1 家）');
    expect(leadBulkAction).toHaveBeenCalledWith(['c1'], 'assign', null);
    expect(document.body.querySelector('[aria-label="改负责人"] .el-alert')?.textContent).toContain('没有权限改这家');
  });

  it('新建客户必须有名称，没填联系人就不提交联系人', async () => {
    allow(...all);
    const warning = vi.spyOn(ElMessage, 'warning');
    vi.mocked(createLeadCompany).mockRejectedValueOnce(new Error('这家公司已经存在'));
    await open();
    await click('新建客户');
    await click('保存');
    expect(warning).toHaveBeenCalledWith('请填写公司名称');
    expect(createLeadCompany).not.toHaveBeenCalled();
    const dialog = document.body.querySelector('[aria-label="新建客户"]')!;
    const name = dialog.querySelector('input')!;
    name.value = '虚构公司';
    name.dispatchEvent(new Event('input'));
    await flushPromises();
    await click('保存');
    expect(createLeadCompany).toHaveBeenCalledWith({
      name: '虚构公司',
      website_url: '',
      country_code: '',
      company_type: undefined,
      notes: '',
      contact: undefined
    });
    expect(dialog.textContent).toContain('这家公司已经存在');
  });

  it('带 open 参数直接打开客户详情，关闭后去掉参数', async () => {
    allow('view_leadcompany');
    const { router } = await open('/list?open=c1&grade=A');
    expect(fetchLeadCompany).toHaveBeenCalledWith('c1');
    await click('关闭');
    expect(router.currentRoute.value.query).toEqual({ grade: 'A' });
    await router.push('/list?open=c1');
    await flushPromises();
    expect(fetchLeadCompany).toHaveBeenCalledTimes(2);
  });

  it('给联系人生成开发信后刷新详情和列表', async () => {
    allow(...all);
    vi.mocked(queueSequence).mockResolvedValue('已开始生成');
    await open('/list?open=c1');
    await click('生成开发信');
    expect(queueSequence).toHaveBeenCalledWith('p1');
    expect(fetchLeadCompany).toHaveBeenCalledTimes(2);
    expect(fetchLeadCompanies).toHaveBeenCalledTimes(2);
  });

  it.each([
    ['公司已排除', { ...detail, grade: 'EXCLUDE' }],
    ['联系人没有邮箱', { ...detail, contacts: [{ ...contact, email: '' }] }],
    ['开发信还在进行', { ...detail, contacts: [{ ...contact, sequence: { id: 's1', status: 'ACTIVE' } }] }],
    ['正在生成', { ...detail, contacts: [{ ...contact, generate_status: 'RUNNING' }] }]
  ])('%s时不能生成开发信', async (_name, company) => {
    allow(...all);
    vi.mocked(fetchLeadCompany).mockResolvedValue(company as never);
    await open('/list?open=c1');
    expect(buttons('生成开发信')).toHaveLength(0);
  });

  it('核验进行中每 4 秒刷新，完成后刷新列表并停止', async () => {
    allow(...all);
    await open('/list?open=c1');
    vi.useFakeTimers();
    vi.mocked(verifyLeadCompany).mockResolvedValue({ ...detail, verify_status: 'RUNNING' } as never);
    await click('重新核验');
    await vi.advanceTimersByTimeAsync(4000);
    expect(fetchLeadCompany).toHaveBeenCalledTimes(2);
    expect(fetchLeadCompanies).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(8000);
    expect(fetchLeadCompany).toHaveBeenCalledTimes(2);
  });

  it('标不合适：选原因，选“其他”要写说明；标了以后不能写开发信，可以恢复', async () => {
    allow(...all);
    const unfit = {
      ...detail,
      status: 'DISQUALIFIED',
      status_label: '不开发',
      unfit_reason_label: '其他',
      unfit_note: '只做租赁',
      unfit_by_name: '业务员甲',
      unfit_at: '2026-12-24T01:00:00Z'
    };
    vi.mocked(markLeadUnfit).mockResolvedValue(unfit as never);
    vi.mocked(restoreLead).mockResolvedValue(detail as never);
    await open('/list?open=c1');
    expect(buttons('生成开发信')).toHaveLength(1);
    await click('不合适');
    const box = document.body.querySelector<HTMLElement>('[role="dialog"][aria-label^="不合适"]')!;
    const confirm = () => [...box.querySelectorAll('button')].find(item => item.textContent?.trim() === '确定')!;
    expect(confirm().disabled).toBe(true);
    const pick = async (name: string) => {
      [...box.querySelectorAll('.el-radio')]
        .find(item => item.textContent?.trim() === name)!
        .querySelector('input')!
        .click();
      await flushPromises();
    };
    await pick('同行工厂');
    expect(confirm().disabled).toBe(false);
    await pick('其他');
    expect(confirm().disabled).toBe(true);
    const note = box.querySelector<HTMLInputElement>('input[aria-label="说明"]')!;
    note.value = '只做租赁';
    note.dispatchEvent(new Event('input'));
    await flushPromises();
    confirm().click();
    await flushPromises();
    expect(markLeadUnfit).toHaveBeenCalledWith('c1', 'OTHER', '只做租赁');
    expect(document.body.textContent).toContain('不开发：其他，只做租赁（业务员甲');
    expect(buttons('不合适')).toHaveLength(0);
    expect(buttons('生成开发信')).toHaveLength(0);
    await click('恢复');
    expect(restoreLead).toHaveBeenCalledWith('c1');
    expect(buttons('生成开发信')).toHaveLength(1);
    expect(fetchLeadCompanies).toHaveBeenCalledTimes(3);
  });

  it('列表里显示不合适的原因', async () => {
    allow(...all);
    vi.mocked(fetchLeadCompanies).mockResolvedValue({
      data: [{ ...row, status_label: '不开发', unfit_reason_label: '同行工厂', unfit_note: '自有工厂' }],
      meta: { total: 1, total_pages: 1 }
    } as never);
    await open();
    expect(wrapper.find('[title="自有工厂"]').text()).toBe('同行工厂');
  });

  it('人工定级要写理由；人工等级可以交回系统', async () => {
    allow(...all);
    const warning = vi.spyOn(ElMessage, 'warning');
    vi.mocked(fetchLeadCompany).mockResolvedValue({ ...detail, grade_source: 'MANUAL' } as never);
    vi.mocked(setLeadGrade).mockResolvedValue(detail as never);
    await open('/list?open=c1');
    await click('人工定级');
    await click('保存');
    expect(warning).toHaveBeenCalledWith('请选择等级并写理由');
    expect(setLeadGrade).not.toHaveBeenCalled();
    await click('交回系统');
    expect(setLeadGrade).toHaveBeenCalledWith('c1', '', '');
  });
});
