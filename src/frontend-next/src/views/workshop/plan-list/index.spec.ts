import { type VueWrapper, flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import ElementPlus, { ElDatePicker, ElDropdownItem } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useMenuTodoStore } from '@/store/modules/menu-todos';
import { button } from '@/test/list-page';
import EmployeeAssignmentsDialog from '@/components/workshop/EmployeeAssignmentsDialog.vue';
import type { ScheduleItem } from '@/types/productionScheduling';
import WorkshopPlanListView from './index.vue';

const state = vi.hoisted(() => ({
  route: { name: 'workshop-metalworking-plan', path: '/workshop/metalworking', query: { schedule_id: 'schedule-1' } },
  push: vi.fn(),
  replace: vi.fn(),
  fetchScheduleItems: vi.fn(),
  fetchSchedulePlanCategories: vi.fn().mockResolvedValue(['METAL', 'CUTTING', 'SEWING', 'ASSEMBLY']),
  fetchPlanWageStatuses: vi.fn()
}));
vi.mock('vue-router', () => ({
  useRoute: () => state.route,
  useRouter: () => ({ push: state.push, replace: state.replace })
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { id: 7, is_superuser: true },
    initialized: true,
    identityReady: true,
    identityGeneration: 0,
    identityRequestGeneration: 0,
    hasPermission: () => true
  })
}));
vi.mock('@/api/productionScheduling', () => ({
  fetchScheduleItems: state.fetchScheduleItems,
  fetchSchedulePlanCategories: state.fetchSchedulePlanCategories
}));
vi.mock('@/api/workshopReporting', () => ({ fetchPlanWageStatuses: state.fetchPlanWageStatuses }));
vi.mock('@/views/workshop/wage-schemes/WageSchemeDetailDialog.vue', () => ({
  default: { props: ['schemeId'], template: '<div data-testid="wage-dialog" :data-scheme="schemeId" />' }
}));

const item: ScheduleItem = {
  id: 'product-plan-1',
  schedule_id: 'schedule-1',
  product_line_id: 'line-1',
  schedule_number: 'PC-1',
  production_task_id: 'task-1',
  task_number: 'SC-1',
  sales_order_number: null,
  customer_name: '客户',
  customer_id: 'customer-1',
  product: {
    product_name: '折叠椅',
    specification: '旧复合规格',
    specification_display: '45×52×47',
    color_name: '酒红色',
    material: '尼龙'
  },
  planned_quantity: 100,
  unit_name: '把',
  image_file_id: null,
  plan_date: '2026-10-18',
  craft_names: ['金工'],
  line_number: 1,
  job_status: 'IN_PROGRESS',
  job_status_display: '进行中',
  production_task_status: 'IN_PRODUCTION'
};
let wrapper: VueWrapper | undefined;

beforeEach(() => {
  setActivePinia(createPinia());
  vi.clearAllMocks();
  state.route.name = 'workshop-metalworking-plan';
  state.fetchScheduleItems.mockResolvedValue({
    data: [item],
    meta: { total: 1, page: 1, page_size: 50, total_pages: 1 }
  });
  state.fetchPlanWageStatuses.mockResolvedValue([]);
});
afterEach(() => {
  wrapper?.unmount();
  wrapper = undefined;
});

async function setup() {
  wrapper = mount(WorkshopPlanListView, {
    global: { plugins: [ElementPlus], stubs: { EmployeeAssignmentsDialog: true, WorkshopEmployeeRoster: true } }
  });
  await flushPromises();
  return wrapper;
}

describe('作业计划列表', () => {
  it.each([
    ['RETURNED', '修改退回的工价'],
    ['PENDING_APPROVAL', '查看工价']
  ])('工价 %s 时菜单写“%s”，点开是这份工价', async (status, label) => {
    state.fetchPlanWageStatuses.mockResolvedValue([
      {
        schedule_product_id: item.id,
        workshop_id: 'w',
        craft_id: 'c',
        status,
        scheme_id: 'scheme-1',
        can_report: false
      }
    ]);
    const page = await setup();
    const { actions } = page.getComponent({ name: 'WorkshopPlanTaskActions' }).props();
    const action = actions.find((entry: { label: string }) => entry.label === label);
    action.run(item);
    await flushPromises();
    expect(page.getComponent('[data-testid="wage-dialog"]').attributes('data-scheme')).toBe('scheme-1');
    expect(state.push).not.toHaveBeenCalled();
  });

  it('员工派工旁边能打开本车间的员工名单', async () => {
    state.route.name = 'workshop-cutting-plan';
    const page = await setup();
    const manage = page.get('[data-testid="manage-employees"]');
    expect(manage.element.nextElementSibling?.textContent?.trim()).toBe('员工派工');
    await manage.trigger('click');
    await flushPromises();
    expect(page.getComponent({ name: 'WorkshopEmployeeRoster' }).props('workshopName')).toBe('车缝车间');
  });

  it('同任务只占一行，裁剪领料直接按任务进入，不带产品颜色', async () => {
    state.route.name = 'workshop-cutting-plan';
    const navy = {
      ...item,
      id: 'navy',
      product_line_id: 'navy-line',
      planned_quantity: 700,
      product: { ...item.product, color_name: '藏青', material: '涤纶布' }
    };
    state.fetchScheduleItems.mockResolvedValue({
      data: [{ ...item, planned_quantity: 400 }, navy],
      meta: { total: 1 }
    });
    const view = await setup();
    expect(view.findAll('.el-table__body tbody tr')).toHaveLength(1);
    expect(view.get('.el-table').text()).toContain('1,100 把');
    expect(view.get('footer').text()).toContain('共 1 条');
    expect(state.fetchScheduleItems).toHaveBeenCalledWith(expect.objectContaining({ page_by: 'task' }));
    const summary = view.get('[data-colors]');
    expect(summary.findAll('span').map(cell => cell.text())).toEqual(['酒红色', '+1', '尼龙']);
    await summary.trigger('mouseenter');
    await vi.waitFor(() => {
      const table = document.querySelector('.product-details-popper[aria-hidden="false"] table');
      expect(Array.from(table?.querySelectorAll('th') ?? [], cell => cell.textContent)).toEqual([
        '颜色',
        '材质',
        '数量'
      ]);
      expect(
        Array.from(table!.querySelectorAll('tbody tr'), row => Array.from(row.children, cell => cell.textContent))
      ).toEqual([
        ['酒红色', '尼龙', '400 把'],
        ['藏青', '涤纶布', '700 把']
      ]);
    });
    await summary.trigger('mouseleave');
    await view.get('button[aria-label="选择 SC-1 的操作"]').trigger('click');
    await flushPromises();
    expect(document.querySelector('[role="dialog"][aria-label*="款色明细"]')).toBeNull();
    const issue = view.findAllComponents(ElDropdownItem).find(menu => menu.text() === '生产领料')!;
    issue.vm.$emit('click');
    await flushPromises();
    expect(view.findAllComponents(ElDropdownItem).some(menu => menu.text().includes('藏青'))).toBe(false);
    expect(state.push).toHaveBeenCalledExactlyOnceWith({
      name: 'material-issue-new',
      query: {
        production_task_id: item.production_task_id,
        plan_category: 'CUTTING',
        issue_scope: 'TASK_CUTTING'
      }
    });
  });

  it.each(['SEWING', 'ASSEMBLY'])('%s 多色生产领料直接按整单进入，跳过选色', async category => {
    state.route.name = category === 'SEWING' ? 'workshop-sewing-plan' : 'workshop-assembly-plan';
    const navy = {
      ...item,
      id: 'navy',
      product_line_id: 'navy-line',
      product: { ...item.product, color_name: '藏青' }
    };
    state.fetchScheduleItems.mockResolvedValue({ data: [item, navy], meta: { total: 1 } });
    const view = await setup();
    await view.get('button[aria-label="选择 SC-1 的操作"]').trigger('click');
    await flushPromises();
    view
      .findAllComponents(ElDropdownItem)
      .find(menu => menu.text() === '生产领料')!
      .vm.$emit('click');
    await flushPromises();
    expect(view.findAllComponents(ElDropdownItem).some(menu => menu.text().includes('藏青'))).toBe(false);
    expect(state.push).toHaveBeenCalledExactlyOnceWith({
      name: 'material-issue-new',
      query: {
        production_task_id: item.production_task_id,
        issue_scope: `TASK_${category}`,
        plan_category: category
      }
    });
  });

  it('金工多色直接按任务领管材', async () => {
    const second = { ...item, id: 'navy', product_line_id: 'navy-line' };
    state.fetchScheduleItems.mockResolvedValue({ data: [item, second], meta: { total: 1 } });
    const view = await setup();
    await view.get('button[aria-label="选择 SC-1 的操作"]').trigger('click');
    await flushPromises();
    view
      .findAllComponents(ElDropdownItem)
      .find(menu => menu.text() === '生产领料')!
      .vm.$emit('click');
    expect(state.push).toHaveBeenCalledWith({
      name: 'material-issue-new',
      query: {
        production_task_id: item.production_task_id,
        plan_category: 'METAL',
        issue_scope: 'TASK_METAL'
      }
    });
  });

  it('装配管材、原材料和车缝部位只用一次生产领料', async () => {
    state.route.name = 'workshop-assembly-plan';
    const second = {
      ...item,
      id: 'navy',
      product_line_id: 'navy-line',
      product: { ...item.product, color_name: '藏青' }
    };
    state.fetchScheduleItems.mockResolvedValue({ data: [item, second], meta: { total: 1 } });
    const view = await setup();
    await view.get('button[aria-label="选择 SC-1 的操作"]').trigger('click');
    await flushPromises();
    const menus = view.findAllComponents(ElDropdownItem);
    expect(menus.filter(menu => menu.text() === '生产领料')).toHaveLength(1);
    expect(menus.some(menu => menu.text() === '合并领管材')).toBe(false);
    menus.find(menu => menu.text() === '生产领料')!.vm.$emit('click');
    expect(state.push).toHaveBeenCalledWith({
      name: 'material-issue-new',
      query: {
        production_task_id: item.production_task_id,
        plan_category: 'ASSEMBLY',
        issue_scope: 'TASK_ASSEMBLY'
      }
    });
  });

  it('多款按单位分别合计，整单跨过百个排产产品时分批查工价状态', async () => {
    const products = Array.from({ length: 101 }, (_, index) => ({
      ...item,
      id: String(index),
      planned_quantity: 1,
      unit_name: index ? '套' : '件',
      product: { ...item.product, product_name: index ? '茶几' : '折叠椅' }
    }));
    state.fetchScheduleItems.mockResolvedValue({ data: products, meta: { total: 1 } });
    const view = await setup();
    expect(view.get('.el-table').text()).toContain('1 件 / 100 套');
    expect(view.get('.el-table').text()).toContain('折叠椅 +1');
    expect(
      state.fetchPlanWageStatuses.mock.calls.map(([params]) => params.schedule_product_ids.split(',').length)
    ).toEqual([100, 1]);
  });
  it.each([
    ['workshop-metalworking-plan', 'METAL', '金工计划', '金工回货日期'],
    ['workshop-cutting-plan', 'CUTTING', '裁剪计划', '车缝回货日期'],
    ['workshop-sewing-plan', 'SEWING', '车缝计划', '车缝回货日期'],
    ['workshop-assembly-plan', 'ASSEMBLY', '装配计划', '成品入库日期']
  ])('%s 共用页签和列，按本车间的日期和类别读取', async (routeName, category, title, dateLabel) => {
    state.route.name = routeName;
    const view = await setup();
    expect(view.findAll('[role="tab"]').map(tab => tab.text())).toEqual([
      '金工计划',
      '裁剪计划',
      '车缝计划',
      '装配计划'
    ]);
    expect(view.get('.plan-tabs .is-active').text()).toBe(title);
    expect(view.get('h1').text()).toBe('作业计划');
    await button(view, '员工派工').trigger('click');
    expect(view.getComponent(EmployeeAssignmentsDialog).props('category')).toBe(category);
    expect(view.findAll('.el-table__header th .cell').map(cell => cell.text())).toEqual([
      '生产任务单号',
      '排产单号',
      '产品名称 / 规格',
      '颜色 / 材质',
      '排产数量',
      '厂内工艺',
      dateLabel,
      '作业进度',
      '工价',
      '操作'
    ]);
    expect(view.get('[data-colors]').text()).not.toContain('+');
    const row = view.get('.el-table__body tbody tr').text();
    expect(row).toContain('45×52×47');
    expect(row).not.toContain('旧复合规格');
    expect(row).toContain('酒红色');
    expect(row).toContain('尼龙');
    expect(state.fetchScheduleItems).toHaveBeenCalledWith(
      expect.objectContaining({ category, schedule_id: 'schedule-1' })
    );
  });

  it('历史接口缺独立规格或材质时保留原规格并明确空材质，不猜测拆分', async () => {
    state.fetchScheduleItems.mockResolvedValue({
      data: [{ ...item, product: { product_name: '折叠椅', specification: '旧规格/原材质', color_name: '蓝色' } }],
      meta: { total: 1 }
    });
    const view = await setup();
    expect(view.get('.el-table__body tbody tr').text()).toContain('旧规格/原材质');
    expect(view.findAll('[data-colors] span').map(cell => cell.text())).toEqual(['蓝色', '—']);
  });

  it('页签移动后仍按真实路由切换并保留排产上下文', async () => {
    const view = await setup();
    const sewingTab = view.findAll('[role="tab"]').find(tab => tab.text() === '车缝计划')!;
    await sewingTab.trigger('click');
    expect(state.push).toHaveBeenCalledWith({ name: 'workshop-sewing-plan', query: { schedule_id: 'schedule-1' } });
  });

  it('刷新、重置和查询按钮仍调用既有接口', async () => {
    const view = await setup();
    await view.get('.list-search input').setValue('折叠椅');
    await view.get('form').trigger('submit');
    await flushPromises();
    expect(state.fetchScheduleItems).toHaveBeenLastCalledWith(expect.objectContaining({ search: '折叠椅', page: 1 }));
    await button(view, '重置').trigger('click');
    await flushPromises();
    expect(state.fetchScheduleItems).toHaveBeenLastCalledWith(expect.objectContaining({ search: undefined, page: 1 }));
    expect((view.get('.list-search input').element as HTMLInputElement).value).toBe('');
    await button(view, '刷新').trigger('click');
    await flushPromises();
    expect(state.fetchScheduleItems).toHaveBeenCalledTimes(4);
  });

  it('日期按本车间计划节点筛选，清空日期后不再带日期条件', async () => {
    const view = await setup();
    const picker = view.getComponent(ElDatePicker);
    picker.vm.$emit('update:modelValue', ['2026-10-01', '2026-10-31']);
    await flushPromises();
    expect(state.fetchScheduleItems).toHaveBeenLastCalledWith(
      expect.objectContaining({ date_from: '2026-10-01', date_to: '2026-10-31' })
    );
    picker.vm.$emit('update:modelValue', null);
    await flushPromises();
    expect(state.fetchScheduleItems).toHaveBeenLastCalledWith(
      expect.objectContaining({ date_from: undefined, date_to: undefined })
    );
  });

  it('完成进度和预计工价：一致时合计，不一致时提示分款查看，工价接口失败时不冒充未建工价', async () => {
    const second = { ...item, id: 'navy', product_line_id: 'navy-line' };
    const status = {
      schedule_product_id: item.id,
      status: 'APPROVED',
      progress_percent: 35,
      estimated_wage: '100.50',
      plan_status: 'IN_PROGRESS',
      plan_status_display: '进行中'
    };
    state.fetchScheduleItems.mockResolvedValue({ data: [item, second], meta: { total: 1 } });
    state.fetchPlanWageStatuses.mockResolvedValue([
      status,
      { ...status, schedule_product_id: 'navy', estimated_wage: '20' }
    ]);
    const view = await setup();
    expect(view.get('[data-progress]').text()).toBe('完成进度 35%');
    expect(view.get('[data-wage]').text()).toBe('预计工价 ¥120.5');

    state.fetchPlanWageStatuses.mockResolvedValue([status]);
    await button(view, '刷新').trigger('click');
    await flushPromises();
    expect(view.get('[data-progress]').text()).toBe('完成进度 分款查看');
    expect(view.get('[data-wage]').text()).toBe('预计工价 分款查看');

    state.fetchPlanWageStatuses.mockRejectedValue(new Error('network'));
    await button(view, '刷新').trigger('click');
    await flushPromises();
    expect(view.get('[data-progress]').text()).toBe('完成进度 加载失败');
    expect(view.text()).toContain('状态加载失败');
    expect(view.text()).toContain('工价状态加载失败，报工入口已停用，请刷新重试。');
  });

  it('查看报工记录按生产任务进入，各款工艺不同时不带工艺', async () => {
    state.route.name = 'workshop-sewing-plan';
    const second = { ...item, id: 'navy', product_line_id: 'navy-line' };
    const status = { schedule_product_id: item.id, status: 'APPROVED', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    state.fetchScheduleItems.mockResolvedValue({ data: [item, second], meta: { total: 1 } });
    state.fetchPlanWageStatuses.mockResolvedValue([
      status,
      { ...status, schedule_product_id: 'navy', craft_id: 'craft-2' }
    ]);
    const view = await setup();
    await view.get('button[aria-label="选择 SC-1 的操作"]').trigger('click');
    await flushPromises();
    view
      .findAllComponents(ElDropdownItem)
      .find(menu => menu.text() === '查看报工记录')!
      .vm.$emit('click');
    expect(state.push).toHaveBeenCalledExactlyOnceWith({
      name: 'work-report-days',
      query: {
        production_task_id: 'task-1',
        workshop_id: 'workshop-1',
        craft_id: undefined,
        plan_category: 'SEWING'
      }
    });
  });
});

describe('只看逾期', () => {
  it('页签标出每张计划的逾期数，勾选后只读逾期的，换车间时带着走', async () => {
    const todos = useMenuTodoStore();
    todos.plans = { METAL: 18, ASSEMBLY: 12 };
    const view = await setup();
    expect(view.findAll('.plan-tabs__late').map(tag => tag.text())).toEqual(['18', '12']);
    expect(state.fetchScheduleItems.mock.lastCall![0].late).toBeUndefined();
    await view.get('.el-checkbox input').setValue(true);
    await flushPromises();
    expect(state.fetchScheduleItems.mock.lastCall![0]).toMatchObject({ late: true, page: 1 });
    expect(state.replace).toHaveBeenCalledWith({ query: { schedule_id: 'schedule-1', late: '1' } });
  });

  it('看不到报工的岗位没有这个筛选', async () => {
    expect((await setup()).find('.el-checkbox').exists()).toBe(false);
  });
});
