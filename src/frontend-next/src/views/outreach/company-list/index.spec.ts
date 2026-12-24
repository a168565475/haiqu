import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { ElMessage, ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  createLeadCompany,
  fetchLeadCompanies,
  fetchLeadCompany,
  leadBulkAction,
  queueSequence,
  setLeadGrade,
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
    verify_statuses: [],
    letter_stages: [],
    owners: [{ value: '7', label: '业务员甲' }],
    source_channels: [],
    search_methods: [{ value: 'GUIDED', label: '指令搜索' }],
    contact_finders: [{ code: 'x', name: '渠道甲' }]
  })),
  createLeadCompany: vi.fn(),
  queueSequence: vi.fn(),
  leadBulkAction: vi.fn(),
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
  status_label: '新线索',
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
    const names = ['新建客户', '导入名单', '重新核验', '改负责人', '生成开发信', '人工定级', '找同类', 'AI 背调'];
    expect(names.filter(name => buttons(name).length)).toEqual([]);
    wrapper.unmount();
    allow(...all, 'add_assistantthread');
    await open('/list?open=c1');
    await selectRow();
    expect(names.filter(name => !buttons(name).length)).toEqual([]);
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
