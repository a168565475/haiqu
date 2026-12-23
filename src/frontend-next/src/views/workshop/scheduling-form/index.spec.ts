import { flushPromises, mount } from '@vue/test-utils';
import { createPinia } from 'pinia';
import ElementPlus, { ElCheckbox, ElDatePicker, ElInputNumber, ElMessage, ElSelect } from 'element-plus';
import { AxiosError } from 'axios';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import ProductionTaskSelectDialog from '@/components/productionScheduling/ProductionTaskSelectDialog.vue';
import type {
  ScheduleOptions,
  ScheduleTaskCandidate,
  ScheduleTaskProduct,
  ScheduleWriteItem
} from '@/types/productionScheduling';
import { newDraft, validationMessage } from './draft';
import type { TaskDraft } from './draft';
import ProductionSchedulingFormView from './index.vue';

const api = vi.hoisted(() => ({
  fetchSchedule: vi.fn(),
  fetchOptions: vi.fn(),
  fetchTask: vi.fn(),
  update: vi.fn(),
  create: vi.fn(),
  push: vi.fn(),
  replace: vi.fn(),
  routeParams: { scheduleId: 'schedule-1' } as Record<string, string>
}));
vi.mock('@/api/productionScheduling', () => ({
  fetchSchedule: api.fetchSchedule,
  fetchScheduleOptions: api.fetchOptions,
  fetchTaskCandidate: api.fetchTask,
  updateSchedule: api.update,
  createSchedulesBatch: api.create,
  scheduleProductImageUrl: () => '/product.png'
}));
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: api.routeParams }),
  useRouter: () => ({ push: api.push, replace: api.replace })
}));

const options: ScheduleOptions = {
  crafts: [
    {
      id: 'metal',
      name: '管材加工',
      craft_type: 'INTERNAL',
      craft_type_display: '厂内工艺',
      plan_category: 'METAL',
      workshop_name: '金工车间'
    },
    {
      id: 'print',
      name: '丝印',
      craft_type: 'EXTERNAL',
      craft_type_display: '厂外工艺',
      plan_category: null,
      workshop_name: null
    }
  ],
  plan_categories: [],
  customers: []
};

function product(id: string, line: number, quantity: number): ScheduleTaskProduct {
  return {
    id,
    product_id: `product-${line}`,
    line_number: line,
    product_number: `P-${line}`,
    product_code: `CODE-${line}`,
    item_number: `ITEM-${line}`,
    product_name: `产品${line}`,
    specification: '47×55×79 cm',
    color_name: '酒红色',
    color_code: 'RED',
    quantity,
    unit_id: 'unit-1',
    unit_name: '套',
    image_file_id: null,
    bom_status: 'VERIFIED',
    bom_status_display: '已确认',
    purchase_status: 'ORDER_COMPLETED',
    purchase_status_display: '已完成采购'
  };
}

function source(): ScheduleTaskCandidate {
  return {
    id: 'task-1',
    task_number: 'HT-001',
    order_number: 'ORDER-1',
    sales_order_number: null,
    customer_id: 'customer-1',
    customer_name: '客户',
    order_date: '2026-10-01',
    delivery_date: '2026-11-05',
    salesperson_name: '业务员',
    follower_names: ['跟单员'],
    planned_start_date: '2026-10-20',
    planned_end_date: '2026-11-02',
    status: 'IN_PRODUCTION',
    status_display: '生产中',
    product_count: 2,
    selectable: false,
    unselectable_reason: '已有有效排产计划',
    existing_schedule_id: 'schedule-1',
    source_revision_hash: 'current-in-production-revision',
    product_summaries: [],
    products: [product('line-1', 1, 100), product('line-2', 2, 60)]
  };
}

function savedItems(): ScheduleWriteItem[] {
  return [
    {
      product_line_id: 'line-1',
      planned_quantity: 80,
      material_inbound_date: '2026-10-21',
      metal_return_date: '2026-10-24',
      sewing_return_date: '2026-10-27',
      finished_inbound_date: '2026-11-01',
      craft_ids: ['metal', 'print']
    },
    {
      product_line_id: 'line-2',
      planned_quantity: 30,
      material_inbound_date: '2026-10-22',
      metal_return_date: '2026-10-25',
      sewing_return_date: '2026-10-28',
      finished_inbound_date: '2026-11-02',
      craft_ids: ['metal']
    }
  ];
}

const wrappers: ReturnType<typeof mount>[] = [];
beforeEach(() => {
  vi.clearAllMocks();
  api.routeParams.scheduleId = 'schedule-1';
  api.fetchOptions.mockResolvedValue(options);
  api.fetchTask.mockResolvedValue(source());
  api.fetchSchedule.mockResolvedValue({
    etag: '"schedule-v3"',
    data: {
      id: 'schedule-1',
      production_task_id: 'task-1',
      source_revision_hash: 'saved-ready-revision',
      products: savedItems()
        .reverse()
        .map(({ craft_ids, ...item }) => ({
          ...item,
          crafts: craft_ids.map(id => ({ ...options.crafts.find(craft => craft.id === id)!, is_active: true }))
        }))
    }
  });
  api.update.mockResolvedValue({ data: { id: 'schedule-1' }, etag: '"schedule-v4"' });
  api.create.mockResolvedValue({ data: [{ id: 'schedule-1' }] });
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
  ElMessage.closeAll();
});

type Wrapper = ReturnType<typeof mount>;
async function fillPlan(wrapper: Wrapper) {
  const dates = wrapper.get('[aria-label="排产日期"]').findAllComponents(ElDatePicker);
  ['2026-10-21', '2026-10-24', '2026-10-27', '2026-11-01'].forEach((date, index) =>
    dates[index + 2]!.vm.$emit('update:modelValue', date)
  );
  wrapper.get('[aria-label="排产工艺"]').findComponent(ElSelect).vm.$emit('update:modelValue', ['metal']);
  await flushPromises();
}
async function submit(wrapper: Wrapper, text: string) {
  await wrapper
    .findAll('button')
    .find(button => button.text().startsWith(text))!
    .trigger('click');
  await flushPromises();
}

describe('进行中排产编辑回填', () => {
  async function render() {
    const wrapper = mount(ProductionSchedulingFormView, {
      global: {
        plugins: [ElementPlus, createPinia()],
        stubs: {
          ProductionTaskSelectDialog: true,
          AppWindowDialog: {
            props: ['modelValue'],
            template: '<div v-if="modelValue" role="dialog"><slot /><slot name="footer" /></div>'
          }
        }
      }
    });
    wrappers.push(wrapper);
    await flushPromises();
    return wrapper;
  }

  it('新增默认只选最新 BOM 已确认产品，未确认和未建立产品保持可见且禁选', async () => {
    delete api.routeParams.scheduleId;
    const task = source();
    task.products = [
      product('line-1', 1, 100),
      { ...product('line-2', 2, 60), bom_status: 'PENDING_CONFIRMATION', bom_status_display: '待确认' },
      { ...product('line-3', 3, 40), bom_status: 'NOT_CREATED', bom_status_display: '未建立' }
    ];
    const wrapper = await render();
    wrapper.findComponent(ProductionTaskSelectDialog).vm.$emit('select', [task]);
    await flushPromises();

    expect(wrapper.findAll('tbody tr')).toHaveLength(3);
    const choices = wrapper.findAllComponents(ElCheckbox);
    expect(choices.map(choice => choice.props('modelValue'))).toEqual([true, false, false]);
    expect(choices.map(choice => choice.props('disabled'))).toEqual([false, true, true]);
    expect(wrapper.text()).toContain('最新 BOM 未确认，暂不可排产');
    expect(wrapper.text()).toContain('未建立 BOM，暂不可排产');
    expect(wrapper.findAllComponents(ElInputNumber).map(input => input.props('disabled'))).toEqual([false, true, true]);

    const plan = savedItems()[0]!;
    const dateInputs = wrapper.get('[aria-label="排产日期"]').findAllComponents(ElDatePicker);
    [plan.material_inbound_date, plan.metal_return_date, plan.sewing_return_date, plan.finished_inbound_date].forEach(
      (date, index) => dateInputs[index + 2]!.vm.$emit('update:modelValue', date)
    );
    wrapper.get('[aria-label="排产工艺"]').findComponent(ElSelect).vm.$emit('update:modelValue', ['metal']);
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text().startsWith('批量生成排产'))!
      .trigger('click');
    await flushPromises();
    expect(api.create).toHaveBeenCalledWith({
      schedules: [
        {
          production_task_id: 'task-1',
          source_revision_hash: task.source_revision_hash,
          planned_start_date: '2026-10-20',
          planned_end_date: '2026-11-02',
          client_request_id: expect.any(String),
          items: [{ ...savedItems()[0], planned_quantity: 100, craft_ids: ['metal'] }]
        }
      ]
    });
  });

  it('批量生成时每张任务使用自己填写的开工和完工日期', async () => {
    delete api.routeParams.scheduleId;
    const first = source();
    first.products = [product('a', 1, 10), product('c', 3, 17)];
    const second = { ...source(), id: 'task-2', task_number: 'HT-002', products: [product('b', 1, 20)] };
    const wrapper = await render();
    wrapper.findComponent(ProductionTaskSelectDialog).vm.$emit('select', [first, second]);
    await flushPromises();
    const groups = wrapper.findAll('.schedule-plan-fields');
    expect(groups.map(group => group.attributes('aria-label'))).toEqual(['HT-001', 'HT-002']);
    groups[1]!.findAllComponents(ElDatePicker)[0]!.vm.$emit('update:modelValue', '2026-10-25');
    groups[1]!.findAllComponents(ElDatePicker)[1]!.vm.$emit('update:modelValue', '2026-11-04');
    await wrapper
      .findAll('button')
      .find(button => button.text().startsWith('批量填入'))!
      .trigger('click');
    const batch = wrapper.get('[role="dialog"]');
    const dates = batch.findAllComponents(ElDatePicker);
    ['2026-10-21', '2026-10-24', '2026-10-27', '2026-11-01'].forEach((date, index) =>
      dates[index + 2]!.vm.$emit('update:modelValue', date)
    );
    batch.findAllComponents(ElSelect)[0]!.vm.$emit('update:modelValue', ['metal']);
    await batch
      .findAll('button')
      .find(button => button.text() === '确认选择')!
      .trigger('click');
    await flushPromises();
    groups[1]!.findAllComponents(ElDatePicker)[4]!.vm.$emit('update:modelValue', '2026-10-29');
    groups[1]!.findAllComponents(ElSelect)[1]!.vm.$emit('update:modelValue', ['print']);
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text().startsWith('批量生成排产'))!
      .trigger('click');
    await flushPromises();
    expect(api.create.mock.calls[0]?.[0].schedules).toMatchObject([
      {
        production_task_id: 'task-1',
        planned_start_date: '2026-10-20',
        planned_end_date: '2026-11-02',
        items: [
          { product_line_id: 'a', planned_quantity: 10, sewing_return_date: '2026-10-27', craft_ids: ['metal'] },
          { product_line_id: 'c', planned_quantity: 17, sewing_return_date: '2026-10-27', craft_ids: ['metal'] }
        ]
      },
      {
        production_task_id: 'task-2',
        planned_start_date: '2026-10-25',
        planned_end_date: '2026-11-04',
        items: [{ product_line_id: 'b', sewing_return_date: '2026-10-29', craft_ids: ['metal', 'print'] }]
      }
    ]);
  });

  it('编辑保留原计划勾选，并允许勾选后续已确认产品补排', async () => {
    const saved = savedItems()[0]!;
    api.fetchSchedule.mockResolvedValue({
      etag: '"schedule-v3"',
      data: {
        id: 'schedule-1',
        production_task_id: 'task-1',
        products: [{ ...saved, crafts: options.crafts }]
      }
    });
    const wrapper = await render();
    expect(wrapper.findAll('tbody tr')).toHaveLength(2);
    expect(wrapper.findAllComponents(ElCheckbox).map(choice => choice.props('modelValue'))).toEqual([true, false]);
    await wrapper.findAll('input[type="checkbox"]')[1]!.setValue(true);
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text() === '保存排产')!
      .trigger('click');
    await flushPromises();
    expect(api.update).toHaveBeenCalledWith(
      'schedule-1',
      {
        source_revision_hash: 'current-in-production-revision',
        planned_start_date: '2026-10-20',
        planned_end_date: '2026-11-02',
        items: [saved, { ...saved, product_line_id: 'line-2', planned_quantity: 60 }]
      },
      '"schedule-v3"'
    );
  });

  it('已排产品最新 BOM 变为未确认时保留原勾选与数据，明确阻止保存而非悄悄丢弃', async () => {
    const task = source();
    task.products![0]!.bom_status = 'PENDING_CONFIRMATION';
    task.products![0]!.bom_status_display = '待确认';
    api.fetchTask.mockResolvedValue(task);
    const warning = vi.spyOn(ElMessage, 'warning');
    const wrapper = await render();
    const choices = wrapper.findAllComponents(ElCheckbox);
    expect(choices.map(choice => choice.props('modelValue'))).toEqual([true, true]);
    expect(choices[0]!.props('disabled')).toBe(true);
    expect(wrapper.findAllComponents(ElInputNumber)[0]!.props('modelValue')).toBe(80);
    await wrapper
      .findAll('button')
      .find(button => button.text() === '保存排产')!
      .trigger('click');
    await flushPromises();
    expect(warning).toHaveBeenCalledWith(expect.stringContaining('最新 BOM 未确认'));
    expect(api.update).not.toHaveBeenCalled();
    warning.mockRestore();
  });

  it('按产品行回填数量、四个日期和内外工艺，并使用当前来源版本及原ETag保存', async () => {
    const wrapper = await render();

    expect(api.fetchSchedule).toHaveBeenCalledWith('schedule-1');
    expect(api.fetchTask).toHaveBeenCalledWith('task-1');
    expect(wrapper.get('h1').text()).toBe('编辑排产');
    expect(wrapper.findAll('tbody tr')).toHaveLength(2);
    expect(wrapper.findAllComponents(ElInputNumber).map(input => input.props('modelValue'))).toEqual([80, 30]);
    const dates = wrapper.findAllComponents(ElDatePicker);
    expect(dates).toHaveLength(6);
    expect(dates.slice(0, 2).map(input => input.props('modelValue'))).toEqual(['2026-10-20', '2026-11-02']);
    expect(dates.slice(2).map(input => input.props('placeholder'))).toEqual(Array(4).fill('各产品不同'));
    expect(wrapper.findAllComponents(ElSelect)[0]!.props('modelValue')).toEqual(['metal']);
    expect(wrapper.findAllComponents(ElSelect)[1]!.props('placeholder')).toBe('各产品不同');
    expect(
      wrapper.findAll('tbody tr').map(row =>
        row
          .findAll('td')
          .slice(-6)
          .map(cell => cell.text())
      )
    ).toEqual([
      ['2026-10-21', '2026-10-24', '2026-10-27', '2026-11-01', '管材加工', '丝印'],
      ['2026-10-22', '2026-10-25', '2026-10-28', '2026-11-02', '管材加工', '—']
    ]);

    await wrapper
      .findAll('button')
      .find(button => button.text() === '保存排产')!
      .trigger('click');
    await flushPromises();

    expect(api.update).toHaveBeenCalledWith(
      'schedule-1',
      {
        source_revision_hash: 'current-in-production-revision',
        planned_start_date: '2026-10-20',
        planned_end_date: '2026-11-02',
        items: savedItems()
      },
      '"schedule-v3"'
    );
    expect(api.create).not.toHaveBeenCalled();
    expect(api.replace).toHaveBeenCalledWith('/workshop/scheduling/schedule-1');
  });

  it('旧单修改一个日期、清空厂外工艺，只把所改字段同步到勾选产品', async () => {
    const wrapper = await render();
    wrapper.findAllComponents(ElDatePicker)[2]!.vm.$emit('update:modelValue', '2026-10-23');
    await wrapper.get('button[aria-label="统一清空厂外工艺"]').trigger('click');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '保存排产')!
      .trigger('click');
    await flushPromises();
    expect(api.update.mock.calls[0]?.[1].items).toEqual(
      savedItems().map(item => ({
        ...item,
        material_inbound_date: '2026-10-23',
        craft_ids: ['metal']
      }))
    );
  });

  it('产品名称和颜色分列，编号与规格在名称下方；多张任务时才有生产任务单列', async () => {
    const wrapper = await render();
    const headers = () => wrapper.findAll('.el-table__header th').map(cell => cell.text());
    expect(headers()).toEqual([
      '序号',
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
    const cells = wrapper
      .get('tbody tr')
      .findAll('td')
      .map(cell => cell.text());
    expect(cells[2]).toBe('产品1ITEM-1 · 47×55×79 cm');
    expect(cells[3]).toBe('酒红色');
    expect(cells[5]).toBe('100 套');
  });

  it('更换任务单先确认，重新选到同一张任务单时沿用原请求编号', async () => {
    delete api.routeParams.scheduleId;
    const wrapper = await render();
    await wrapper
      .findAll('button')
      .find(button => button.text() === '选择任务单')!
      .trigger('click');
    expect(wrapper.findComponent(ProductionTaskSelectDialog).props('modelValue')).toBe(true);
    wrapper.findComponent(ProductionTaskSelectDialog).vm.$emit('update:modelValue', false);
    wrapper.findComponent(ProductionTaskSelectDialog).vm.$emit('select', [source()]);
    await flushPromises();
    await fillPlan(wrapper);
    api.create.mockRejectedValueOnce(new Error('网络中断'));
    await submit(wrapper, '批量生成排产');
    expect(wrapper.get('.el-alert').text()).toContain('网络中断');

    await wrapper
      .findAll('button')
      .find(button => button.text() === '更换任务单')!
      .trigger('click');
    expect(wrapper.get('[role="dialog"]').text()).toContain('当前排产明细将被清空');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '继续更换')!
      .trigger('click');
    expect(wrapper.findComponent(ProductionTaskSelectDialog).props('modelValue')).toBe(true);
    wrapper.findComponent(ProductionTaskSelectDialog).vm.$emit('select', [source()]);
    await flushPromises();
    await fillPlan(wrapper);
    await submit(wrapper, '批量生成排产');
    const requestIds = api.create.mock.calls.map(([payload]) => payload.schedules[0].client_request_id);
    expect(requestIds[1]).toBe(requestIds[0]);
    expect(api.replace).toHaveBeenCalledWith('/workshop/scheduling/schedule-1');
  });

  it('保存遇到版本冲突时保留填写并提示核对，不跳走', async () => {
    const error = new AxiosError('conflict');
    error.response = { status: 412, data: {} } as never;
    api.update.mockRejectedValue(error);
    const wrapper = await render();
    wrapper.findAllComponents(ElInputNumber)[0]!.vm.$emit('update:modelValue', 66);
    await submit(wrapper, '保存排产');
    expect(wrapper.get('.el-alert').text()).toContain('排产版本已更新。填写已保留，请先在排产列表核对。');
    expect(wrapper.findAllComponents(ElInputNumber)[0]!.props('modelValue')).toBe(66);
    expect(api.replace).not.toHaveBeenCalled();
  });

  it('原排产读取失败时不显示空表单，可重新加载', async () => {
    api.fetchSchedule.mockRejectedValueOnce(new Error('读取失败'));
    const wrapper = await render();
    expect(wrapper.get('[role="alert"]').text()).toContain('读取失败');
    expect(wrapper.find('tbody tr').exists()).toBe(false);
    await wrapper
      .findAll('button')
      .find(button => button.text() === '重新加载')!
      .trigger('click');
    await flushPromises();
    expect(wrapper.findAll('tbody tr')).toHaveLength(2);
  });
});

describe('保存前逐项校验', () => {
  const task = (overrides: Partial<TaskDraft> = {}): TaskDraft => ({ ...source(), sharedPlan: {}, ...overrides });
  const complete = {
    material_inbound_date: '2026-10-21',
    metal_return_date: '2026-10-24',
    sewing_return_date: '2026-10-27',
    finished_inbound_date: '2026-11-01',
    internal_craft_ids: ['metal']
  };

  it('按任务单、勾选、任务状态、数量、日期、工艺的顺序提示第一条', () => {
    expect(validationMessage([], [])).toBe('请选择生产任务单。');
    const current = task();
    expect(validationMessage([current], [])).toBe('请至少勾选一个产品。');
    const item = newDraft(current, product('line-1', 1, 100));
    expect(
      validationMessage(
        [{ ...current, scheduling_ready: false, scheduling_blockers: ['BOM 未确认', '未采购'] }],
        [item]
      )
    ).toBe('BOM 未确认，未采购');
    expect(validationMessage([current, task({ id: 'task-2', task_number: 'HT-002' })], [item])).toBe(
      '生产任务单 HT-002 至少勾选一个产品。'
    );
    expect(validationMessage([current], [{ ...item, planned_quantity: 101 }])).toBe(
      '第 1 个产品的排产数量必须是 1 到 100 的整数。'
    );
    expect(validationMessage([current], [item])).toBe('产品1：请填齐四个入库、回货日期。');
    current.sharedPlan = { ...complete, internal_craft_ids: [] };
    expect(validationMessage([current], [item])).toBe('产品1：请至少选择一项厂内或厂外工艺。');
    current.sharedPlan = complete;
    expect(validationMessage([current], [item])).toBe('');
  });
});
