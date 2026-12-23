import { reactive } from 'vue';
import { flushPromises, mount } from '@vue/test-utils';
import { createPinia } from 'pinia';
import ElementPlus from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ScheduleExecutionSummary } from '@/types/scheduleExecution';
import ProductionSchedulingDetailView from './index.vue';
import ExecutionOverview from './modules/execution-overview.vue';

const api = vi.hoisted(() => ({ fetch: vi.fn(), summary: vi.fn(), voidSchedule: vi.fn(), push: vi.fn() }));
const state = vi.hoisted(() => ({ route: {} as { params: { scheduleId: string } }, permissions: new Set<string>() }));
vi.mock('@/api/productionScheduling', () => ({
  fetchSchedule: api.fetch,
  voidSchedule: api.voidSchedule,
  scheduleProductImageUrl: () => '/product.png'
}));
vi.mock('@/api/scheduleExecution', () => ({ fetchScheduleExecutionSummary: api.summary }));
vi.mock('vue-router', () => ({ useRoute: () => state.route, useRouter: () => ({ push: api.push }) }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { is_superuser: false },
    hasPermission: (permission: string) => state.permissions.has(permission)
  })
}));

function schedule(id = 'schedule-1') {
  return {
    id,
    schedule_number: 'PC-001',
    production_task_id: 'task-1',
    record_status: 'ACTIVE',
    record_status_display: '有效',
    source_current_status: 'READY',
    source_is_archived: false,
    version: 1,
    source: { task_number: 'HT-001', delivery_date: '2026-11-05' },
    created_by: { id: 'employee-1', name: '业务员' },
    created_at: '2026-10-20',
    products: [
      {
        id: 'schedule-product-1',
        product_line_id: 'product-line-1',
        line_number: 1,
        planned_quantity: 1000,
        source_quantity: 1000,
        unit_name: '套',
        image_file_id: null,
        product: {
          product_name: '导演椅',
          item_number: 'XY-144',
          specification: '47×55×79 cm 酒红色 PE',
          specification_display: '47×55×79 cm',
          color_name: '酒红色',
          material: 'PE'
        },
        material_inbound_date: '2026-10-21',
        metal_return_date: '2026-10-27',
        sewing_return_date: '2026-10-29',
        finished_inbound_date: '2026-11-02',
        crafts: []
      }
    ]
  };
}
function summary(id = 'schedule-1'): ScheduleExecutionSummary {
  return {
    schedule_id: id,
    products: [
      {
        schedule_product_id: 'schedule-product-1',
        internal_plans: [],
        estimated_wage: '100.00',
        reported_amount: '0.00',
        estimated_amount_status: 'READY',
        reported_amount_status: 'READY',
        outsourcing: { allowed: true, records: [], planned_amount: '20.00' },
        material_issues: { allowed: true, records: [] }
      }
    ],
    totals: {
      estimated_wage: '100.00',
      reported_amount: '0.00',
      outsourcing_planned_amount: '20.00',
      complete_scope: true,
      reason: ''
    }
  };
}
const wrappers: ReturnType<typeof mount>[] = [];
function fact(wrapper: ReturnType<typeof mount>, label: string) {
  return wrapper
    .findAll('header dl > div')
    .find(item => item.get('dt').text() === label)!
    .get('dd')
    .text();
}
async function createView() {
  const wrapper = mount(ProductionSchedulingDetailView, {
    global: {
      plugins: [ElementPlus, createPinia()],
      stubs: {
        ProductionTimeline: true,
        ExecutionOverview: true,
        AppWindowDialog: { template: '<div><slot /><slot name="footer" /></div>' }
      }
    }
  });
  wrappers.push(wrapper);
  await flushPromises();
  return wrapper;
}
beforeEach(() => {
  vi.clearAllMocks();
  state.route = reactive({ params: { scheduleId: 'schedule-1' } });
  state.permissions = new Set([
    'production_scheduling.change_productionschedule',
    'production_scheduling.void_productionschedule'
  ]);
  api.fetch.mockResolvedValue({ data: schedule(), etag: '"v1"' });
  api.summary.mockResolvedValue(summary());
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
});

describe('排产详情执行汇总接入', () => {
  it('在基本信息先显示生产任务单号，再显示排产计划号', async () => {
    const wrapper = await createView();
    const fields = wrapper.findAll('header dl > div').slice(0, 2);
    expect(fields.map(field => [field.get('dt').text(), field.get('dd').text()])).toEqual([
      ['生产任务单号', 'HT-001'],
      ['排产计划号', 'PC-001']
    ]);
  });

  it.each([
    ['READY', 'ACTIVE', false, true, true],
    ['IN_PRODUCTION', 'ACTIVE', false, true, true],
    ['COMPLETED', 'ACTIVE', false, true, false],
    ['IN_PRODUCTION', 'VOID', false, true, false],
    ['IN_PRODUCTION', 'ACTIVE', true, true, false],
    ['IN_PRODUCTION', 'ACTIVE', false, false, false]
  ] as const)(
    '编辑入口遵守任务%s、排产%s、归档%s、权限%s',
    async (status, recordStatus, archived, permitted, visible) => {
      const value = {
        ...schedule(),
        source_current_status: status,
        record_status: recordStatus,
        source_is_archived: archived
      };
      api.fetch.mockResolvedValue({ data: value, etag: '"v1"' });
      if (!permitted) state.permissions.delete('production_scheduling.change_productionschedule');
      const wrapper = await createView();
      const edit = wrapper.findAll('button').find(button => button.text() === '编辑排产');
      expect(Boolean(edit)).toBe(visible);
      if (edit) {
        await edit.trigger('click');
        expect(api.push).toHaveBeenCalledWith('/workshop/scheduling/schedule-1/edit');
      }
    }
  );

  it('分别展示规格、颜色、材质和后端汇总金额', async () => {
    const wrapper = await createView();
    expect(wrapper.get('[data-field="specification"]').text()).toBe('47×55×79 cm');
    expect(wrapper.get('[data-field="color"]').text()).toBe('酒红色');
    expect(wrapper.get('[data-field="material"]').text()).toBe('PE');
    expect(wrapper.findAll('.el-table__header th').map(cell => cell.text())).toEqual([
      '图片',
      '产品名称',
      '颜色',
      '材质',
      '订单数量',
      '排产数量',
      '材料入库',
      '金工回货',
      '车缝回货',
      '成品入库',
      '厂内工艺',
      '厂外工艺'
    ]);
    expect(fact(wrapper, '报工总价（预计）')).toBe('¥100.00');
    expect(fact(wrapper, '已报工金额')).toBe('¥0.00');
    expect(api.summary).toHaveBeenCalledWith('schedule-1');
  });
  it('总额不可用时不拿产品部分金额拼出总额', async () => {
    const value = summary();
    value.totals = {
      estimated_wage: null,
      reported_amount: null,
      outsourcing_planned_amount: null,
      complete_scope: false,
      reason: '部分车间无查看权限，无法汇总全部金额。'
    };
    api.summary.mockResolvedValue(value);
    const wrapper = await createView();
    expect(fact(wrapper, '报工总价（预计）')).toBe('—');
    // 用户此前已要求移除汇总提示；缺值仍保持未知。
    expect(wrapper.text()).not.toContain('部分车间无查看权限');
    expect(fact(wrapper, '可见关联外发计划金额')).toBe('—');
  });
  it('规格清理后为空时显示缺值，不回退原拼接规格', async () => {
    const value = schedule();
    value.products[0]!.product.specification_display = '';
    api.fetch.mockResolvedValue({ data: value, etag: '"v1"' });
    const wrapper = await createView();
    expect(wrapper.get('[data-field="specification"]').text()).toBe('—');
    expect(wrapper.get('[data-field="color"]').text()).toBe('酒红色');
    expect(wrapper.get('[data-field="material"]').text()).toBe('PE');
  });
  it('关联加载失败保留基本详情与操作并可单独重试', async () => {
    api.summary.mockRejectedValueOnce(new Error('network unavailable'));
    const wrapper = await createView();
    expect(wrapper.text()).toContain('导演椅');
    expect(wrapper.text()).toContain('整单作废');
    expect(wrapper.text()).toContain('编辑排产');
    expect(fact(wrapper, '已报工金额')).toBe('—');
    const retry = wrapper.findAll('button').find(button => button.text() === '重试关联信息')!;
    await retry.trigger('click');
    await flushPromises();
    expect(api.fetch).toHaveBeenCalledOnce();
    expect(api.summary).toHaveBeenCalledTimes(2);
    expect(fact(wrapper, '已报工金额')).toBe('¥0.00');
  });
  it('切换排产后忽略旧汇总响应', async () => {
    let resolveOld: (value: ScheduleExecutionSummary) => void = () => {};
    api.summary.mockImplementationOnce(
      () =>
        new Promise<ScheduleExecutionSummary>(resolve => {
          resolveOld = resolve;
        })
    );
    const wrapper = await createView();
    api.fetch.mockResolvedValue({ data: schedule('schedule-2'), etag: '"v2"' });
    const next = summary('schedule-2');
    next.totals.reported_amount = '88.00';
    api.summary.mockResolvedValue(next);
    state.route.params.scheduleId = 'schedule-2';
    await flushPromises();
    resolveOld(summary());
    await flushPromises();
    expect(fact(wrapper, '已报工金额')).toBe('¥88.00');
  });
  it('整单作废继续携带原ETag和原因，成功后刷新关联信息', async () => {
    api.voidSchedule.mockResolvedValue({
      data: { ...schedule(), record_status: 'VOID', record_status_display: '已作废' },
      etag: '"v2"'
    });
    const wrapper = await createView();
    await wrapper
      .findAll('button')
      .find(button => button.text() === '整单作废')!
      .trigger('click');
    await wrapper.get('textarea').setValue('计划调整');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '确认作废')!
      .trigger('click');
    await flushPromises();
    expect(api.voidSchedule).toHaveBeenCalledWith('schedule-1', '计划调整', '"v1"');
    expect(api.summary).toHaveBeenCalledTimes(2);
    expect(wrapper.findAll('button').some(button => button.text() === '编辑排产')).toBe(false);
  });
  it('作废原因少于两个字时不提交，继续填写后提示消失', async () => {
    const wrapper = await createView();
    await wrapper
      .findAll('button')
      .find(button => button.text() === '整单作废')!
      .trigger('click');
    await wrapper.get('textarea').setValue('错');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '确认作废')!
      .trigger('click');
    expect(wrapper.text()).toContain('作废原因至少 2 个字。');
    expect(api.voidSchedule).not.toHaveBeenCalled();
    await wrapper.get('textarea').setValue('错单');
    expect(wrapper.text()).not.toContain('作废原因至少 2 个字。');
  });
  it('多个产品逐行显示，点选另一行后执行信息跟着切换', async () => {
    const value = schedule();
    const [first] = value.products;
    value.products.push({
      ...first!,
      id: 'schedule-product-2',
      product_line_id: 'product-line-2',
      product: { ...first!.product, color_name: '蓝色' }
    });
    api.fetch.mockResolvedValue({ data: value, etag: '"v1"' });
    const data = summary();
    data.products.push({ ...data.products[0]!, schedule_product_id: 'schedule-product-2' });
    api.summary.mockResolvedValue(data);
    const wrapper = await createView();
    expect(wrapper.findAll('[data-field="color"]').map(cell => cell.text())).toEqual(['酒红色', '蓝色']);
    const overview = () => wrapper.getComponent(ExecutionOverview).props();
    expect(overview()).toMatchObject({
      productLineId: 'product-line-1',
      summary: { schedule_product_id: 'schedule-product-1' }
    });
    await wrapper.findAll('.el-table__body tbody tr')[1]!.trigger('click');
    expect(overview()).toMatchObject({
      productLineId: 'product-line-2',
      summary: { schedule_product_id: 'schedule-product-2' },
      active: true
    });
  });
  it('排产读取失败时显示原因并可重新加载', async () => {
    api.fetch.mockRejectedValueOnce(new Error('network unavailable'));
    const wrapper = await createView();
    expect(wrapper.get('[role="alert"]').text()).toContain('排产详情加载失败。');
    expect(api.summary).not.toHaveBeenCalled();
    await wrapper
      .findAll('button')
      .find(button => button.text() === '重新加载')!
      .trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('导演椅');
  });
});
