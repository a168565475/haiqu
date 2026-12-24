import { RouterLinkStub, enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import { createPinia } from 'pinia';
import { ElOption, ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useAuthStore } from '@/stores/auth';
import type {
  DirectorActivity,
  DirectorJob,
  DirectorOverview,
  DirectorPage,
  DirectorRecord
} from '@/types/workshopDirectorWorkbench';
import WorkshopDirectorWorkbench from './modules/director-workbench.vue';

const api = vi.hoisted(() => ({ overview: vi.fn(), items: vi.fn(), detail: vi.fn(), activity: vi.fn() }));
vi.mock('@/api/workshopDirectorWorkbench', () => ({
  getDirectorOverview: api.overview,
  getDirectorItems: api.items,
  getDirectorDetail: api.detail,
  getDirectorActivity: api.activity
}));
enableAutoUnmount(afterEach);
const job: DirectorJob = {
  id: 'plan1',
  task_id: 'task1',
  task_number: 'SC-101',
  schedule_number: 'PC-201',
  product_name: '折叠椅',
  craft_name: '金工',
  category: 'METAL',
  stage: 'working',
  due_date: '2026-11-25',
  days_remaining: -1,
  latest_date: '2026-11-26',
  latest_operation: '弯管',
  progress_percent: 0.3,
  order_quantities: [{ unit: '张', quantity: '5000' }],
  quantity: { target: '90', done: '60', remaining: '30', unit: '支', reason: '' }
};
const overview: DirectorOverview = {
  as_of: '2026-11-26',
  workshop: 'METAL',
  workshops: ['METAL'],
  counts: { working: 4, late: 1, today: 1, planned: 2, completed: 3 },
  upcoming: ['11-26', '11-27', '11-28', '11-29', '11-30', '12-01', '12-02'].map((d, i) => ({
    date: `2026-${d}`,
    count: i < 2 ? 1 : 0
  })),
  jobs: [job, { ...job, id: 'plan2', days_remaining: 0 }, { ...job, id: 'plan3', days_remaining: 2 }]
};
const record: DirectorRecord = {
  id: 'line1',
  date: '2026-11-26',
  number: 'BG-301',
  task_number: 'SC-101',
  product_name: '折叠椅',
  name: '弯管',
  quantity: '20',
  unit: '支',
  job_id: 'plan1'
};
const activity: DirectorActivity = {
  available: true,
  start_date: '2026-11-01',
  end_date: '2026-11-26',
  record_count: 3,
  task_count: 2,
  day_count: 1,
  quantities: [{ unit: '支', quantity: '60' }],
  records: [record]
};
const meta = { total: 1, page: 1, page_size: 20, total_pages: 1 };
const result = <T>(data: T): DirectorPage<T> => ({ data, meta });
async function render(superuser = false) {
  const pinia = createPinia();
  if (superuser) useAuthStore(pinia).user = { is_superuser: true } as never;
  const page = mount(WorkshopDirectorWorkbench, {
    global: {
      plugins: [pinia],
      stubs: {
        RouterLink: RouterLinkStub,
        MessagePanel: true,
        ElPagination: true,
        AppWindowDialog: { props: ['title'], template: '<div role="dialog"><header>{{ title }}</header><slot /></div>' }
      }
    }
  });
  await flushPromises();
  return { page, auth: useAuthStore(pinia) };
}
beforeEach(() => {
  vi.resetAllMocks();
  api.overview.mockResolvedValue(overview);
  api.items.mockResolvedValue(result([job]));
  api.activity.mockResolvedValue(result(activity));
  api.detail.mockResolvedValue({
    job,
    operations: [{ name: '弯管', ...job.quantity }],
    reports: [record],
    receipts: null
  });
});

describe('车间主管工作台', () => {
  it('过了期限还没开工的也算超期，排在最前，可以直接去作业计划', async () => {
    const planned: DirectorJob = {
      ...job,
      id: 'plan0',
      stage: 'planned',
      days_remaining: -18,
      latest_date: null,
      latest_operation: '',
      progress_percent: null
    };
    api.overview.mockResolvedValue({
      ...overview,
      counts: { working: 1, late: 3, today: 0, planned: 26, completed: 1 },
      late_stages: { planned: 2, working: 1 },
      urgent: [planned, job]
    });
    const { page } = await render(true);
    expect(page.get('.headline').text().replace(/\s+/g, '')).toBe('有27项没做完，3项已过期限');
    expect(page.get('[data-key=late] .wait').text()).toBe('最久晚 18 天');
    expect(page.get('[data-key=planned] .wait').text()).toBe('2 项已过期限');
    expect(page.get('[data-key=planned]').classes()).toContain('is-late');
    expect(page.get('[data-key=today]').classes()).toContain('is-idle');
    const first = page.get('.job-row');
    expect(first.text()).toContain('还没开工');
    expect(first.get('.countdown').text()).toBe('已超 18 天');
    expect(first.getComponent(RouterLinkStub).props('to')).toEqual({
      name: 'workshop-metalworking-plan',
      query: { search: 'SC-101' }
    });
  });
  it('没有计划时写明当前没有在制', async () => {
    api.overview.mockResolvedValue({ ...overview, jobs: [], counts: { ...overview.counts, working: 0 } });
    const { page } = await render();
    expect(page.get('.empty-jobs').text()).toContain('当前没有');
  });
  it('单岗直接看自己车间的产品和排产倒计时，按任务号打开工序、报工记录', async () => {
    const { page } = await render();
    expect(page.find('.workshop-select').exists()).toBe(false);
    expect(page.get('.current-workshop').text()).toBe('金工车间');
    expect(page.findAll('.countdown').map(el => el.text())).toEqual(['已超 1 天', '今天到期', '还剩 2 天']);
    expect(page.get('.job-row').text()).toContain('弯管 今日报工');
    expect(page.get('.job-row').text()).toContain('该工序还差 30 支');
    expect(page.get('.job-row').text()).toContain('5,000 张');
    expect(page.get('.progress').text()).toBe('0.3%');
    expect(page.get('.job-row .meter i').attributes('style')).toContain('0.3%');
    await page.get('.job-row').trigger('click');
    await flushPromises();
    expect(api.detail).toHaveBeenLastCalledWith('METAL', 'plan1', expect.any(AbortSignal));
    const dialog = page.get('[role=dialog]');
    expect(dialog.text()).toContain('PC-201');
    expect(dialog.text()).toContain('工序进度');
    expect(dialog.text()).toContain('BG-301');
  });

  it('选日期查看当天排程，点待办进相应清单，再点任务并返回', async () => {
    const { page } = await render();
    await page.findAll('.week-trend button')[1].trigger('click');
    await flushPromises();
    expect(api.items).toHaveBeenLastCalledWith('METAL', 'day', '2026-11-27', 1, expect.any(AbortSignal), 2);
    await page.get('.flow-card[data-key=planned]').trigger('click');
    await flushPromises();
    expect(api.items).toHaveBeenLastCalledWith('METAL', 'planned', undefined, 1, expect.any(AbortSignal));
    await page.get('[role=dialog] td button').trigger('click');
    await flushPromises();
    expect(page.get('[role=dialog]').text()).toContain('报工记录');
    await page.get('[role=dialog] .back').trigger('click');
    await flushPromises();
    expect(page.get('[role=dialog] th').text()).toBe('生产任务单号');
  });

  it('已完成按作业计划查看，入库数量不会覆盖完成进度', async () => {
    api.overview.mockResolvedValue({ ...overview, workshop: 'ASSEMBLY' });
    const { page } = await render();
    expect(page.get('.progress').text()).toBe('0.3%');
    expect(page.get('.job-row').text()).toContain('累计成品入库 60 支');
    await page.get('.flow-card[data-key=completed]').trigger('click');
    await flushPromises();
    expect(api.items).toHaveBeenLastCalledWith('ASSEMBLY', 'completed', undefined, 1, expect.any(AbortSignal));
  });

  it('工序缺少要求数量时仍展示真实已报产量和单位', async () => {
    api.overview.mockResolvedValue({
      ...overview,
      jobs: [
        {
          ...job,
          progress_percent: null,
          quantity: {
            target: null,
            remaining: null,
            done: '60',
            unit: '支',
            reason: '缺少当前有效的工序要求数量'
          }
        }
      ]
    });
    const { page } = await render();
    const card = page.get('.job-row');
    expect(card.get('.done').text()).toBe('该工序已报 60 支');
    expect(card.get('.quantity-note').text()).toBe('缺少当前有效的工序要求数量');
    expect(card.find('.meter').exists()).toBe(false);
  });

  it('装配汇总按单位分开，切本季后下钻到该期间的入库记录', async () => {
    api.overview.mockResolvedValue({ ...overview, workshop: 'ASSEMBLY', workshops: ['ASSEMBLY'] });
    api.activity.mockResolvedValue(
      result({
        ...activity,
        quantities: [
          { unit: '件', quantity: '1200' },
          { unit: '套', quantity: '20' }
        ]
      })
    );
    const { page } = await render();
    expect(page.findAll('.kpi-values strong').map(el => el.text().replace(/\s/g, ''))).toEqual(['1,200件', '20套']);
    expect(page.get('.director-activity header h2, .director-activity header h3').text()).toBe('装配入库汇总');
    await page.get('.director-activity [data-value=quarter]').trigger('click');
    await flushPromises();
    await page.get('.director-activity footer button').trigger('click');
    await flushPromises();
    expect(api.activity).toHaveBeenLastCalledWith('ASSEMBLY', 'quarter', 1, expect.any(AbortSignal));
    expect(page.get('[role=dialog] header').text()).toBe('本季装配入库记录');
    await page.get('[role=dialog] td button').trigger('click');
    await flushPromises();
    expect(api.detail).toHaveBeenLastCalledWith('ASSEMBLY', 'plan1', expect.any(AbortSignal));
  });

  it('按服务端可见车间切换，切换账号后重新按本人岗位加载，不保留前一车间', async () => {
    api.overview
      .mockResolvedValueOnce({ ...overview, workshops: ['METAL', 'SEWING'] })
      .mockResolvedValueOnce({ ...overview, workshop: 'SEWING', workshops: ['METAL', 'SEWING'] });
    const { page, auth } = await render();
    const select = page.getComponent(ElSelect);
    expect(page.findAllComponents(ElOption).map(option => option.props('label'))).toEqual(['金工车间', '车缝车间']);
    select.vm.$emit('update:modelValue', 'SEWING');
    await flushPromises();
    expect(api.overview).toHaveBeenLastCalledWith('SEWING', expect.any(AbortSignal));
    expect(page.get('.director-activity header h2, .director-activity header h3').text()).toBe('车缝报工汇总');
    auth.identityGeneration += 1;
    await flushPromises();
    expect(api.overview).toHaveBeenLastCalledWith(undefined, expect.any(AbortSignal));
    expect(page.find('.workshop-select').exists()).toBe(false);
  });

  it('缺少报工权限显示原因，查汇总失败可单独重试，空排程保持可读', async () => {
    api.overview.mockResolvedValue({
      ...overview,
      counts: { working: null, planned: null, late: null, today: null, completed: null },
      jobs: [],
      upcoming: overview.upcoming.map(day => ({ ...day, count: 0 }))
    });
    api.activity
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce(result({ ...activity, available: false }));
    const { page } = await render();
    expect(page.find('.job-row').exists()).toBe(false);
    expect(page.get('.empty-jobs').text()).toContain('无法查看');
    expect(page.findAll('.flow-card').every(b => b.attributes('disabled') !== undefined)).toBe(true);
    expect(page.text()).toContain('当天没有');
    expect(api.items).not.toHaveBeenCalled();
    await page.get('.director-activity [role=alert] button').trigger('click');
    await flushPromises();
    expect(page.get('.director-activity .section-state').text()).toContain('没有查看报工记录的权限');
    expect(page.find('.kpi-values').exists()).toBe(false);
  });
});
