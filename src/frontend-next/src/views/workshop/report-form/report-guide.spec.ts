import { DOMWrapper, flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElNotification, ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import ReportForm from './index.vue';

const api = vi.hoisted(() => ({ context: vi.fn(), price: vi.fn(), create: vi.fn(), push: vi.fn(), report: vi.fn() }));
const route = vi.hoisted(() => ({ params: {} as Record<string, string>, query: {} as Record<string, string> }));

vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ back: vi.fn(), push: api.push }) }));
vi.mock('@/api/workshopReporting', () => ({
  createWorkReport: api.create,
  fetchPriceContext: api.price,
  fetchReportingContext: api.context,
  fetchWorkReport: api.report,
  updateWorkReport: vi.fn(),
  fetchPlanWageStatuses: vi.fn().mockResolvedValue([])
}));
vi.mock('@/api/productionScheduling', () => ({
  fetchSchedulePlanCategories: vi.fn().mockResolvedValue(['METAL']),
  fetchScheduleItems: vi.fn().mockResolvedValue({ data: [], meta: { total: 0 } })
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ user: { username: 'director' }, hasPermission: () => true })
}));

const line = (id: string, operation: string, extra = {}) => ({
  id,
  work_item_id: id,
  craft_id: 'craft-1',
  operation_id: id,
  display_name: '扶手管',
  operation_name: operation,
  declared_price: '0.1',
  status: 'ACTIVE',
  counting_mode: 'PIECE',
  order_quantity: '100',
  required_quantity: '200',
  cumulative_quantity: '0',
  ...extra
});
const scheme = (category: string, lines: ReturnType<typeof line>[]) => ({
  id: 'scheme-1',
  revision: 1,
  task_member_ids: ['product-1'],
  production_task: { id: 'task-1', task_number: 'HT26220' },
  scope_craft: { id: 'craft-1', name: '工艺', plan_category: category },
  lines
});

const page = new DOMWrapper(document.body);
const bubble = () => page.find('[data-testid="step-guide"]');
const action = (label: string) => page.findAll('.guide-action').find(item => item.text() === label);
const wrappers: ReturnType<typeof mount>[] = [];

async function openWithGuide(category = 'METAL', lines = [line('l1', '割管'), line('l2', '弯管')]) {
  window.history.replaceState({ guide: true }, '');
  api.price.mockResolvedValue(scheme(category, lines));
  const wrapper = mount(ReportForm, {
    attachTo: document.body,
    global: { plugins: [ElementPlus], stubs: { EmployeeRoster: true } }
  });
  wrappers.push(wrapper);
  await vi.waitFor(() => expect(bubble().exists()).toBe(true));
  return wrapper;
}

async function chooseEmployees(wrapper: ReturnType<typeof mount>, index: number, value: string | string[]) {
  const selects = wrapper.findAllComponents(ElSelect).filter(item => item.find('[aria-label="选择报工员工"]').exists());
  selects[index]!.find<HTMLInputElement>('input').element.focus();
  selects[index]!.vm.$emit('update:modelValue', value);
  await flushPromises();
}
const quantity = (index: number) =>
  page.findAll('[data-testid="quantity-cell"]')[index]!.get<HTMLInputElement>('input');
async function typeQuantity(index: number, value: string) {
  quantity(index).element.focus();
  await quantity(index).setValue(value);
  await quantity(index).trigger('keydown', { key: 'Enter' });
  await flushPromises();
}

beforeEach(() => {
  vi.clearAllMocks();
  route.params = {};
  route.query = { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' };
  api.context.mockResolvedValue({
    schedule_product: {
      id: 'product-1',
      product_line_id: 'line-1',
      production_task_id: 'task-1',
      task_number: 'HT26220'
    },
    schedule_products: [],
    workshops: [{ id: 'workshop-1', name: '车间' }],
    crafts: [{ id: 'craft-1', name: '工艺', workshop_id: 'workshop-1', plan_category: null }],
    employees: [
      { id: 'e1', name: '张三', workshop_id: 'workshop-1' },
      { id: 'e2', name: '李四', workshop_id: 'workshop-1' }
    ],
    operations: [],
    bom_items: []
  });
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
  window.history.replaceState(null, '');
  document.body.innerHTML = '';
});

describe('教我报工', () => {
  it('选一个人不跳走，点“选好了”去填数量，回车到下一道，其余没做可以直接提交', async () => {
    const wrapper = await openWithGuide();
    expect(bubble().text()).toContain('「扶手管 · 割管」是谁做的？几个人一起做的，就都选上');
    expect(bubble().text()).toContain('这道没做就空着，直接点做了的那一行');
    await chooseEmployees(wrapper, 0, ['e1']);
    expect(bubble().text()).toContain('可以选好几个人，已选 1 人');
    await action('选好了')!.trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('张三做「扶手管 · 割管」，做了多少次？');
    expect(bubble().text()).toContain('最多还能报 200 次');
    await typeQuantity(0, '50');
    expect(bubble().text()).toContain('「扶手管 · 弯管」是谁做的？');
    await action('其余的没做，去提交')!.trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('核对一下，对了就点「提交报工」');
    expect(page.get('[data-testid="guide-list"]').text()).toBe('张三 · 扶手管 · 割管：50 次');
    expect(bubble().text()).toContain('工费一共 ¥5');
    expect(api.create).not.toHaveBeenCalled();
  });

  it('几个人一起做时，说明点开一个一个填；报多了马上说', async () => {
    const wrapper = await openWithGuide();
    await chooseEmployees(wrapper, 0, ['e1', 'e2']);
    await action('选好了')!.trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('这 2 个人各做了多少次？点这里，一个一个填');
    await chooseEmployees(wrapper, 1, ['e1']);
    await action('选好了')!.trigger('click');
    await flushPromises();
    quantity(1).element.focus();
    await quantity(1).setValue('300');
    expect(bubble().text()).toContain('报多了：当前最多可报 200，超出 100 次');
    await quantity(1).trigger('keydown', { key: 'Enter' });
    await flushPromises();
    expect(bubble().text()).toContain('报多了');
  });

  it('装配先统一选装配线，再逐道填', async () => {
    const wrapper = await openWithGuide('ASSEMBLY', [line('l1', '堆架子', { display_name: '堆架子' })]);
    expect(bubble().text()).toContain('在哪条装配线做的？这里选一次，整张单都跟着变');
    wrapper
      .findAllComponents(ElSelect)
      .find(item => item.find('[aria-label="统一选择装配线"]').exists())!
      .vm.$emit('update:modelValue', 2);
    await flushPromises();
    expect(bubble().text()).toContain('「堆架子」是谁做的？');
  });

  it('工价没批准时说明原因，可以换一张单', async () => {
    window.history.replaceState({ guide: true }, '');
    api.price.mockRejectedValue(new Error('没有工价'));
    wrappers.push(mount(ReportForm, { attachTo: document.body, global: { plugins: [ElementPlus] } }));
    await vi.waitFor(() => expect(bubble().exists()).toBe(true));
    expect(bubble().text()).toContain('这张单现在不能报工');
    expect(bubble().text()).toContain('厂长批准以后，才能报工');
    await action('换一张单')!.trigger('click');
    await flushPromises();
    expect(page.find('[data-testid="guide-task-picker"]').exists()).toBe(true);
  });

  it('已经报满的工序不再问，全报满时直接说明', async () => {
    await openWithGuide('METAL', [line('l1', '割管', { cumulative_quantity: '200' }), line('l2', '弯管')]);
    expect(bubble().text()).toContain('「扶手管 · 弯管」是谁做的？');
    wrappers.splice(0).forEach(wrapper => wrapper.unmount());
    await openWithGuide('METAL', [line('l1', '割管', { cumulative_quantity: '200' })]);
    expect(bubble().text()).toContain('这张单的活都报完了');
  });

  it('提交成功后说明已经生效，引导结束', async () => {
    const notify = vi.spyOn(ElNotification, 'success').mockImplementation(() => ({ close: vi.fn() }));
    api.create.mockResolvedValue({});
    const wrapper = await openWithGuide();
    await chooseEmployees(wrapper, 0, ['e1']);
    await action('选好了')!.trigger('click');
    await flushPromises();
    await typeQuantity(0, '50');
    await page.get('.wr-report-actions .el-button--primary').trigger('click');
    await flushPromises();
    expect(api.create).toHaveBeenCalledOnce();
    expect(notify).toHaveBeenCalledWith(expect.objectContaining({ title: '报工交上去了' }));
    expect(bubble().exists()).toBe(false);
  });

  it('改交过的报工：先改错的地方，再核对保存', async () => {
    route.params = { reportId: 'report-1' };
    route.query = {};
    const saved = {
      id: 'report-1',
      production_date: '2026-12-28',
      schedule_product_id: 'product-1',
      product_line_id: 'line-1',
      scheme_id: 'scheme-1',
      recorder: '主任甲',
      production_task: { id: 'task-1', task_number: 'HT26220' },
      product: { name: '椅子', number: 'P1' },
      workshop: { id: 'workshop-1', name: '车间' },
      scope_craft: { id: 'craft-1', name: '工艺', plan_category: 'METAL' },
      lines: [
        {
          id: 'saved-1',
          scheme_line_id: 'l1',
          work_item_id: 'l1',
          workshop_employee_id: 'e1',
          employee_name: '张三',
          production_line: null,
          quantity: '50',
          operation_name: '割管',
          display_name: '扶手管'
        }
      ]
    };
    api.report.mockResolvedValue({ data: saved, etag: '"7"' });
    await openWithGuide();
    expect(bubble().text()).toContain('哪里错了就改哪里');
    await action('改好了')!.trigger('click');
    await flushPromises();
    expect(bubble().text()).toContain('点「保存修改」');
    expect(page.get('[data-testid="guide-list"]').text()).toContain('张三 · 扶手管 · 割管：50 次');
  });
});
