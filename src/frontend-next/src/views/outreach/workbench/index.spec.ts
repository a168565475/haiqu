import { flushPromises } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchWeeklyReport, fetchWorkbench } from '@/api/outreach';
import { button, mountListPage } from '@/test/list-page';
import Workbench from './index.vue';

const permissions = vi.hoisted(() => new Set<string>());
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ hasPermission: (name: string) => permissions.has(name) })
}));
vi.mock('@/api/outreach', () => ({
  fetchWorkbench: vi.fn(),
  fetchWeeklyReport: vi.fn(),
  generateWeeklyReport: vi.fn(),
  outreachErrorMessage: (error: Error) => error.message
}));
vi.mock('./modules/week-chart.vue', () => ({ default: { render: () => null } }));

const summary = {
  scope: 'mine',
  name: '业务员甲',
  replies: {
    total: 2,
    interested: 1,
    question: 1,
    items: [
      {
        id: 'm1',
        company_name: '虚构公司甲',
        ai_label: 'INTERESTED',
        ai_label_text: '有兴趣',
        summary: '想看报价',
        received_at: new Date().toISOString()
      }
    ]
  },
  review: {
    total: 1,
    drafting: 3,
    items: [
      {
        id: 's1',
        company_name: '虚构公司乙',
        contact_name: '',
        to_email: 'a@sample.test',
        language: 'de',
        created_at: new Date().toISOString()
      }
    ]
  },
  leads: {
    total: 5,
    a: 2,
    b: 3,
    items: [
      {
        id: 'c1',
        name: '虚构公司丙',
        country_code: 'DE',
        website_domain: 'c.test',
        grade: 'A',
        grade_reason: '卖户外椅 [E1]，有门店 [E2]',
        score: 80,
        score_max: 90
      }
    ]
  },
  sending: { sent_today: 4, queued_today: 1, failed_today: 0, capacity: 40, active_sequences: 9, week: [] },
  mailboxes: [
    { id: 'b1', email: 'sales@sample.test', state: 'PAUSED', note: '退信太多', sent_today: 4, daily_limit: 40 }
  ],
  jobs: { verifying: 2, generating: 0, searching: 0, assistant: 0 },
  assistant: []
};

const view = 'outreach.view_leadcompany';
const assist = 'outreach.add_assistantthread';
let wrapper: VueWrapper;
const names = [
  'inbound',
  'sequences',
  'sequence-review',
  'companies',
  'assistant',
  'search',
  'outbound',
  'send-settings'
];
const open = async () => {
  const page = await mountListPage(
    Workbench,
    '/list',
    names.map(name => `outreach-${name}`)
  );
  wrapper = page.wrapper;
  return page;
};
async function chooseTab(text: string) {
  const tab = wrapper.findAll('.el-radio-button').find(item => item.text().startsWith(text))!;
  await tab.find('input').setValue(true);
  await flushPromises();
}

beforeEach(() => {
  vi.clearAllMocks();
  permissions.clear();
  vi.mocked(fetchWorkbench).mockResolvedValue(summary as never);
});
afterEach(() => {
  wrapper.unmount();
  vi.useRealTimers();
});

describe('获客今日工作台', () => {
  it('没有查看权限时不请求数据', async () => {
    await open();
    expect(wrapper.text()).toContain('当前账号无权查看获客工作台');
    expect(fetchWorkbench).not.toHaveBeenCalled();
  });

  it.each([
    ['replies', '去回复', 'outreach-inbound', { handled: 'false' }],
    ['review', '去审核', 'outreach-sequences', {}],
    ['leads', '去开发', 'outreach-companies', { grade: 'A,B', developed: 'false', ordering: 'score' }]
  ])('任务 %s 进入对应列表并带好筛选', async (key, action, name, query) => {
    permissions.add(view);
    const { router } = await open();
    const card = wrapper.find(`[data-task="${key}"]`);
    expect(card.text()).toContain(action);
    await card.find('button').trigger('click');
    await flushPromises();
    expect(router.currentRoute.value).toMatchObject({ name, query });
  });

  it('做完的任务显示已完成，待处理自动停在还有事的那一类', async () => {
    permissions.add(view);
    vi.mocked(fetchWorkbench).mockResolvedValue({
      ...summary,
      replies: { total: 0, interested: 0, question: 0, items: [] }
    } as never);
    await open();
    expect(wrapper.text()).toContain('今天的任务 1 / 3 已完成');
    expect(wrapper.find('[data-task="replies"]').text()).toContain('已完成');
    expect(wrapper.text()).toContain('虚构公司乙');
  });

  it('每分钟自动刷新，不改用户自己选的页签', async () => {
    permissions.add(view);
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
    await open();
    await chooseTab('好客户');
    expect(wrapper.text()).toContain('卖户外椅，有门店');
    vi.advanceTimersByTime(60_000);
    await flushPromises();
    expect(fetchWorkbench).toHaveBeenCalledTimes(2);
    expect(wrapper.text()).toContain('虚构公司丙');
  });

  it('刷新失败时提示原因，已有内容不清空', async () => {
    permissions.add(view);
    await open();
    vi.mocked(fetchWorkbench).mockRejectedValueOnce(new Error('网络连接异常'));
    await button(wrapper, '刷新').trigger('click');
    await flushPromises();
    expect(wrapper.find('[data-testid="workbench-error"]').text()).toContain('网络连接异常');
    expect(wrapper.text()).toContain('虚构公司甲');
  });

  it('有业务助手权限才有“回复建议”，点了带上这封来信', async () => {
    permissions.add(view);
    await open();
    expect(wrapper.text()).not.toContain('回复建议');
    wrapper.unmount();
    permissions.add(assist);
    const { router } = await open();
    await button(wrapper, '回复建议').trigger('click');
    await flushPromises();
    expect(router.currentRoute.value).toMatchObject({ name: 'outreach-assistant', query: { inbound: 'm1' } });
  });

  it('每周简报只有能看全部开发信的人才读取', async () => {
    permissions.add(view);
    await open();
    expect(fetchWeeklyReport).not.toHaveBeenCalled();
    wrapper.unmount();
    permissions.add('outreach.review_all_sequences');
    vi.mocked(fetchWeeklyReport).mockResolvedValue({ report: null, weeks: [], last_week: '', can_generate: true });
    await open();
    expect(wrapper.text()).toContain('还没有简报');
  });
});
