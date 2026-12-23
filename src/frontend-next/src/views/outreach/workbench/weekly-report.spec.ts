import { flushPromises, mount } from '@vue/test-utils';
import type { VueWrapper } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchWeeklyReport, generateWeeklyReport } from '@/api/outreach';
import WeeklyReportDialog from './modules/weekly-report-dialog.vue';

vi.mock('@/api/outreach', () => ({
  fetchWeeklyReport: vi.fn(),
  generateWeeklyReport: vi.fn(),
  outreachErrorMessage: (error: Error) => error.message
}));

const totals = {
  sent: 100,
  first: 40,
  followups: 60,
  opened: 30,
  open_tracked: 60,
  replies: 3,
  hot: 2,
  interested: 1,
  question: 1,
  bounces: 4,
  unsubscribes: 0,
  new_companies: 12,
  new_ab: 5,
  searches: 2,
  ai_cost_usd: 1.234
};
const report = {
  week_start: '2026-12-07',
  updated_at: '2026-12-14T01:00:00Z',
  summary_zh: '德国回信最多',
  findings: [],
  error: '',
  next_searches: [{ market: 'DE', product: 'camping chair', buyer_type: 'importer', reason_zh: '回信率高' }],
  stats: {
    totals,
    hot_replies: [],
    breakdown: {
      country: [{ key: '德国', contacted: 10, replies: 1, hot: 1, contacted_4w: 50, replies_4w: 5 }],
      company_type: [],
      product: [],
      source: []
    }
  }
};
const page = (value: object | null) =>
  ({ report: value, weeks: ['2026-11-30'], last_week: '2026-12-07', can_generate: true }) as never;

let wrapper: VueWrapper;
async function open() {
  wrapper = mount(WeeklyReportDialog, {
    attachTo: document.body,
    props: { modelValue: true },
    global: { plugins: [ElementPlus] }
  });
  await flushPromises();
}
async function click(text: string) {
  [...document.body.querySelectorAll('button')].find(item => item.textContent?.trim() === text)!.click();
  await flushPromises();
}

beforeEach(() => vi.clearAllMocks());
afterEach(() => wrapper.unmount());

describe('每周简报', () => {
  it('没有简报时生成上周的，生成后重新读取并通知工作台', async () => {
    vi.mocked(fetchWeeklyReport).mockResolvedValueOnce(page(null)).mockResolvedValue(page(report));
    await open();
    await click('生成');
    expect(generateWeeklyReport).toHaveBeenCalledWith('2026-12-07');
    expect(fetchWeeklyReport).toHaveBeenLastCalledWith('2026-12-07');
    expect(wrapper.emitted('generated')).toHaveLength(1);
    const text = document.body.textContent;
    for (const part of ['回信率 7.5%', '50%', '$1.23', '10%', '(5/50)']) expect(text).toContain(part);
  });

  it('生成失败的原因留在窗口里', async () => {
    vi.mocked(fetchWeeklyReport).mockResolvedValue(page(report));
    vi.mocked(generateWeeklyReport).mockRejectedValue(new Error('AI 额度已用完'));
    await open();
    await click('重新生成');
    expect(document.body.querySelector('.el-alert')?.textContent).toContain('AI 额度已用完');
    expect(document.body.textContent).toContain('德国回信最多');
  });

  it('“去搜索”带上市场、品类和买家类型', async () => {
    vi.mocked(fetchWeeklyReport).mockResolvedValue(page(report));
    await open();
    await click('去搜索');
    expect(wrapper.emitted('search')).toEqual([[{ market: 'DE', product: 'camping chair', buyer_type: 'importer' }]]);
  });
});
