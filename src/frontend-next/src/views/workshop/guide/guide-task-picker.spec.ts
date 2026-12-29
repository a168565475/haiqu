import { DOMWrapper, flushPromises, mount } from '@vue/test-utils';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { PlanCategory } from '@/types/productionScheduling';
import type { GuideTopic } from './guide-topics';
import GuideTaskPicker from './guide-task-picker.vue';

const api = vi.hoisted(() => ({ items: vi.fn(), categories: vi.fn(), wages: vi.fn(), push: vi.fn() }));
vi.mock('vue-router', () => ({ useRouter: () => ({ push: api.push }) }));
const identity = vi.hoisted(() => ({
  user: { id: 7 },
  initialized: true,
  identityReady: true,
  identityGeneration: 0,
  identityRequestGeneration: 0
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => identity }));
vi.mock('@/api/productionScheduling', () => ({
  fetchScheduleItems: api.items,
  fetchSchedulePlanCategories: api.categories
}));
vi.mock('@/api/workshopReporting', () => ({ fetchPlanWageStatuses: api.wages }));

const item = (id: string, task: string, craft: string) => ({
  id,
  production_task_id: task,
  task_number: task,
  schedule_id: `schedule-${task}`,
  schedule_number: 'PC-1',
  product: { product_name: '扶手椅', specification: '50*50*80' },
  planned_quantity: 100,
  unit_name: '张',
  plan_date: '2026-12-30',
  craft_names: [craft],
  product_line_id: `line-${id}`,
  production_task_status: 'IN_PRODUCTION',
  job_status_display: '进行中'
});
const wage = (id: string, craft: string, scheme: string | null, status = 'NOT_CREATED', extra = {}) => ({
  schedule_product_id: id,
  workshop_id: 'workshop-1',
  craft_id: craft,
  scheme_id: scheme,
  status,
  ...extra
});

const page = new DOMWrapper(document.body);
const tasks = () => page.findAll('[data-testid="guide-task"]');
let wrapper: ReturnType<typeof mount>;

async function render(category?: PlanCategory, topic: GuideTopic = 'wage') {
  wrapper = mount(GuideTaskPicker, {
    props: { modelValue: true, category, topic },
    global: { plugins: [ElementPlus] }
  });
  await flushPromises();
}

beforeEach(() => {
  vi.clearAllMocks();
  api.categories.mockResolvedValue(['METAL', 'ASSEMBLY']);
  api.items.mockResolvedValue({ data: [item('a', 'HT1', '管材'), item('b', 'HT2', '管材')], meta: { total: 2 } });
  api.wages.mockResolvedValue([wage('a', 'craft-1', null), wage('b', 'craft-1', 'scheme-1', 'PENDING_APPROVAL')]);
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = '';
  sessionStorage.clear();
  vi.useRealTimers();
});

describe('选任务单', () => {
  it('平时只列还没定工价的单，点一下带着引导打开新建页', async () => {
    await render('ASSEMBLY');
    expect(api.items).toHaveBeenCalledWith(expect.objectContaining({ category: 'ASSEMBLY', page_by: 'task' }));
    expect(tasks().map(row => row.get('strong').text())).toEqual(['HT1']);
    await tasks()[0]!.trigger('click');
    expect(api.push).toHaveBeenCalledWith({
      name: 'wage-scheme-new',
      query: { schedule_product_id: 'a', workshop_id: 'workshop-1', craft_id: 'craft-1' },
      state: { guide: true }
    });
    expect(wrapper.emitted('update:modelValue')).toEqual([[false]]);
  });

  it('打几位单号就能找，定过工价的也列出来并写明状态，不能再选', async () => {
    vi.useFakeTimers();
    await render();
    await page.get('input[aria-label="生产任务单号"]').setValue('HT');
    await vi.advanceTimersByTimeAsync(400);
    expect(api.items).toHaveBeenLastCalledWith(expect.objectContaining({ search: 'HT' }));
    expect(tasks()).toHaveLength(2);
    expect(tasks()[1]!.text()).toContain('工价待厂长批');
    await tasks()[1]!.trigger('click');
    expect(api.push).not.toHaveBeenCalled();
  });

  it('一张单有两种工艺要定价时，分开选', async () => {
    api.items.mockResolvedValue({ data: [item('a', 'HT1', '裁剪'), item('b', 'HT1', '车缝')], meta: { total: 1 } });
    api.wages.mockResolvedValue([wage('a', 'craft-1', null), wage('b', 'craft-2', null)]);
    await render();
    await page
      .findAll('button')
      .find(button => button.text() === '车缝')!
      .trigger('click');
    expect(api.push).toHaveBeenCalledWith(
      expect.objectContaining({ query: expect.objectContaining({ craft_id: 'craft-2' }) })
    );
  });

  it('读取失败时可以重试；没有要定价的单时说明白', async () => {
    api.items.mockRejectedValueOnce(new Error('断网'));
    await render();
    expect(page.get('[role="alert"]').text()).toContain('任务单没有读出来');
    api.items.mockResolvedValue({ data: [], meta: { total: 0 } });
    await page
      .findAll('button')
      .find(button => button.text() === '重试')!
      .trigger('click');
    await flushPromises();
    expect(page.text()).toContain('最近的任务单都定过工价了');
  });

  it('报工只列工价已批准、还没报完的单；搜索时说明别的单为什么不能报', async () => {
    vi.useFakeTimers();
    api.items.mockResolvedValue({
      data: [item('a', 'HT1', '管材'), item('b', 'HT2', '管材'), item('c', 'HT3', '管材')],
      meta: { total: 3 }
    });
    api.wages.mockResolvedValue([
      wage('a', 'craft-1', 'scheme-1', 'APPROVED', { can_report: true, plan_status: 'IN_PROGRESS' }),
      wage('b', 'craft-1', 'scheme-2', 'APPROVED', { can_report: false, plan_status: 'COMPLETED' }),
      wage('c', 'craft-1', 'scheme-3', 'PENDING_APPROVAL', { can_report: false })
    ]);
    await render('METAL', 'report');
    expect(tasks().map(row => row.get('strong').text())).toEqual(['HT1']);
    await page.get('input[aria-label="生产任务单号"]').setValue('HT');
    await vi.advanceTimersByTimeAsync(400);
    expect(tasks()[1]!.text()).toContain('已经报完');
    expect(tasks()[2]!.text()).toContain('工价待厂长批');
    await tasks()[0]!.trigger('click');
    expect(api.push).toHaveBeenCalledWith(expect.objectContaining({ name: 'work-report-new', state: { guide: true } }));
  });

  it('领料按整张任务单带过去，金工只有一款时按这一款', async () => {
    api.items.mockResolvedValue({ data: [item('a', 'HT1', '装配'), item('b', 'HT1', '装配')], meta: { total: 1 } });
    api.wages.mockResolvedValue([]);
    await render('ASSEMBLY', 'issue');
    await tasks()[0]!.trigger('click');
    expect(api.push).toHaveBeenLastCalledWith({
      name: 'material-issue-new',
      query: { production_task_id: 'HT1', plan_category: 'ASSEMBLY', issue_scope: 'TASK_ASSEMBLY' },
      state: { guide: true }
    });
    wrapper.unmount();
    api.items.mockResolvedValue({ data: [item('a', 'HT1', '管材')], meta: { total: 1 } });
    await render('METAL', 'issue');
    await tasks()[0]!.trigger('click');
    expect(api.push).toHaveBeenLastCalledWith(
      expect.objectContaining({
        query: {
          production_task_id: 'HT1',
          product_line_id: 'line-a',
          schedule_product_id: 'a',
          plan_category: 'METAL'
        }
      })
    );
  });

  it('半成品入库不列装配；裁剪按排产单进，金工要工价批准了才列', async () => {
    api.categories.mockResolvedValue(['METAL', 'CUTTING', 'ASSEMBLY']);
    await render('CUTTING', 'semi');
    expect(page.findAll('.el-radio-button').map(tab => tab.text())).toEqual(['金工计划', '裁剪计划']);
    await tasks()[0]!.trigger('click');
    expect(api.push).toHaveBeenLastCalledWith({
      name: 'internal-semi-receipt',
      query: { schedule_id: 'schedule-HT1', plan_category: 'CUTTING' },
      state: { guide: true }
    });
    wrapper.unmount();
    api.wages.mockResolvedValue([
      wage('a', 'craft-1', 'scheme-1', 'APPROVED', { can_report: true, progress_percent: 12 })
    ]);
    await render('METAL', 'semi');
    expect(tasks().map(row => row.get('strong').text())).toEqual(['HT1']);
    await tasks()[0]!.trigger('click');
    expect(api.push.mock.lastCall![0].query).toEqual({ schedule_product_id: 'a', plan_category: 'METAL' });
  });

  it('金工上次提交还没核对时，仍从原来的来源进去，不另开一张', async () => {
    api.items.mockResolvedValue({ data: [item('a', 'HT1', '管材'), item('b', 'HT1', '管材')], meta: { total: 1 } });
    api.wages.mockResolvedValue([
      wage('a', 'craft-1', 'scheme-1', 'APPROVED', { can_report: true, progress_percent: 12 })
    ]);
    sessionStorage.setItem('internal-receipt-pending:b:METAL:user:7', '{}');
    await render('METAL', 'semi');
    await tasks()[0]!.trigger('click');
    expect(api.push.mock.lastCall![0].query).toEqual({ schedule_product_id: 'b', plan_category: 'METAL' });
  });

  it('成品入库只有装配，点了在装配计划里打开入库窗口', async () => {
    vi.useFakeTimers();
    // 报完的不能再报工，但正等着入库
    api.wages.mockResolvedValue([
      wage('a', 'craft-1', 'scheme-2', 'APPROVED', { can_report: true, progress_percent: 0 }),
      wage('b', 'craft-1', 'scheme-1', 'APPROVED', { can_report: false, progress_percent: 100 })
    ]);
    await render('METAL', 'finished');
    expect(page.find('.el-radio-button').exists()).toBe(false);
    expect(tasks().map(row => row.get('strong').text())).toEqual(['HT2']);
    await tasks()[0]!.trigger('click');
    expect(api.push).toHaveBeenLastCalledWith({
      name: 'workshop-assembly-plan',
      query: { receipt_plan_id: 'b' },
      state: { guide: true }
    });
    await page.get('input[aria-label="生产任务单号"]').setValue('HT');
    await vi.advanceTimersByTimeAsync(400);
    expect(tasks()[0]!.text()).toContain('还没报工');
  });
});
