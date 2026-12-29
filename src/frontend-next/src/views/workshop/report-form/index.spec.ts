import { DOMWrapper, flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElDatePicker, ElInput, ElMessage, ElMessageBox, ElSelect } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import EmployeeRoster from '../employee-roster/index.vue';
import WorkReportForm from './index.vue';

const mocks = vi.hoisted(() => ({
  context: vi.fn(),
  create: vi.fn(),
  price: vi.fn(),
  report: vi.fn(),
  update: vi.fn(),
  push: vi.fn(),
  back: vi.fn()
}));
const allowed = vi.hoisted(() => new Set<string>());
const route = vi.hoisted(() => ({
  params: { reportId: 'report-1' } as Record<string, string>,
  query: {} as Record<string, string>
}));

vi.mock('vue-router', () => ({
  useRoute: () => route,
  useRouter: () => ({ back: mocks.back, push: mocks.push })
}));
vi.mock('@/api/workshopReporting', () => ({
  createWorkReport: mocks.create,
  fetchPriceContext: mocks.price,
  fetchReportingContext: mocks.context,
  fetchWorkReport: mocks.report,
  updateWorkReport: mocks.update
}));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({
    user: { username: 'wecom_0a1b2c', display_name: 'wecom_0a1b2c', employee: { display_name: '车间主任' } },
    hasPermission: (code: string) => allowed.has(code)
  })
}));

const wrappers: ReturnType<typeof mount>[] = [];
const assemblyEmployees = [
  { id: 'worker-1', name: '员工甲', workshop_id: 'workshop-1' },
  { id: 'worker-2', name: '员工乙', workshop_id: 'workshop-1' },
  { id: 'worker-3', name: '员工丙', workshop_id: 'workshop-1' }
];
const scheme = {
  id: 'scheme-1',
  scheme_number: 'GJ-001',
  status: 'APPROVED',
  status_display: '已批准',
  version: 1,
  revision: 3,
  can_create_change: true,
  parent_scheme: null,
  product_line_id: 'line-1',
  schedule_product_id: 'product-1',
  production_task: { id: 'task-1', task_number: 'TASK-1', order_number: 'ORDER-1' },
  product: { name: '折叠椅', number: 'P-1', specification: '' },
  workshop: { id: 'workshop-1', name: '金工车间' },
  scope_craft: { id: 'craft-1', name: '管材加工', plan_category: 'METAL' },
  crafts: [],
  operation_product_name: '折叠椅',
  effective_from: '2026-09-01',
  effective_to: null,
  remark: '',
  line_count: 1,
  declared_total: '2.3450',
  events: [],
  approved_by: '厂长',
  approved_at: '2026-09-01T00:00:00Z',
  created_by_id: 'employee-1',
  created_by: '负责人',
  created_at: '2026-09-01T00:00:00Z',
  updated_at: '2026-09-01T00:00:00Z',
  lines: [
    {
      id: 'scheme-line-1',
      line_number: 1,
      work_item_id: 'work-item-1',
      craft_id: 'craft-1',
      operation_id: 'operation-1',
      display_name: '前脚切管',
      craft_name: '管材加工',
      operation_name: '切管',
      operation_number: 'OP-1',
      unit_name: '',
      previous_price: null,
      revised_price: null,
      declared_price: '2.3450',
      status: 'ACTIVE',
      note: '',
      bom_component_identity: 'component-1',
      counting_mode: 'PIECE',
      counting_mode_display: '按片',
      order_quantity: '100',
      required_quantity: '200.0000',
      production_description: '按定位线切割',
      production_date_quantity: '1.0000',
      cumulative_quantity: '5.0000',
      last_workshop_employee_id: 'worker-1'
    }
  ]
};

const cuttingScheme = {
  ...scheme,
  task_member_ids: ['product-1', 'product-2'],
  scope_craft: { ...scheme.scope_craft, name: '裁剪', plan_category: 'CUTTING' },
  lines: [
    {
      ...scheme.lines[0],
      display_name: '椅面、扶手',
      operation_name: '整套',
      counting_mode: 'GROUP',
      cutting_components: [
        { component_identity: 'seat', name: '椅面', quantity_per_group: 1, unit: '片' },
        { component_identity: 'arm', name: '扶手', quantity_per_group: 2, unit: '片' }
      ],
      order_quantity: 2000,
      required_quantity: '2000.0000',
      cumulative_quantity: '0.0000',
      declared_price: '0.2000',
      assigned_employees: [],
      source_colors: ['红色', '蓝色'],
      source_products: [
        { color: '红色', material: 'PE', quantity: 1000, unit: '张' },
        { color: '蓝色', material: 'PE', quantity: 1000, unit: '张' }
      ]
    }
  ]
};

beforeEach(() => {
  vi.clearAllMocks();
  route.params = { reportId: 'report-1' };
  route.query = {};
  mocks.report.mockResolvedValue({
    etag: '"report-etag"',
    data: {
      id: 'report-1',
      report_number: 'BG-001',
      production_date: '2026-09-16',
      production_task: { id: 'task-1', task_number: 'TASK-1', order_number: 'ORDER-1' },
      product: { name: '折叠椅', number: 'P-1' },
      product_line_id: 'line-1',
      schedule_product_id: 'product-1',
      workshop: { id: 'workshop-1', name: '金工车间' },
      scheme_id: 'scheme-1',
      scheme_version: 1,
      revision: 1,
      scope_craft: { id: 'craft-1', name: '管材加工', plan_category: 'METAL' },
      completed_plan: false,
      recorder: '负责人',
      updated_by: '负责人',
      total_amount: '4.69',
      line_count: 1,
      created_at: '2026-09-16T00:00:00Z',
      updated_at: '2026-09-16T00:00:00Z',
      lines: [
        {
          id: 'report-line-1',
          line_number: 1,
          scheme_line_id: 'scheme-line-1',
          work_item_id: 'work-item-1',
          workshop_employee_id: 'worker-1',
          employee_name: '员工甲',
          production_line: null,
          display_name: '前脚切管',
          craft_name: '管材加工',
          operation_name: '切管',
          unit_name: '',
          quantity: '2.0000',
          order_quantity_snapshot: 100,
          unit_price: '2.3450',
          amount: '4.69'
        }
      ]
    }
  });
  mocks.context.mockResolvedValue({
    schedule_product: null,
    schedule_products: [
      {
        id: 'product-1',
        product_line_id: 'line-1',
        production_task_id: 'task-1',
        task_number: 'TASK-1',
        product_name: '折叠椅',
        product_number: 'P-1',
        planned_quantity: '100',
        order_quantity: '100',
        unit_name: '件'
      }
    ],
    workshops: [{ id: 'workshop-1', name: '金工车间' }],
    crafts: [{ id: 'craft-1', name: '管材加工', workshop_id: 'workshop-1', plan_category: 'METAL' }],
    operations: [],
    bom_items: [
      {
        id: 'bom-line-1',
        component_identity: 'component-1',
        name: '前脚切管',
        material: '铁',
        specification: '',
        label: '前脚切管-铁',
        source_type: 'METAL',
        component_kind: '',
        pieces_per_product: 2,
        parts_per_product: null,
        pieces_per_part: null,
        unit: '支',
        cutting_sets_per_product: null,
        cutting_pieces_per_set: null
      }
    ],
    employees: [{ id: 'worker-1', name: '员工甲', workshop_id: 'workshop-1' }]
  });
  mocks.price.mockResolvedValue(scheme);
  mocks.update.mockResolvedValue({ data: {}, etag: '"next-etag"' });
});

afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
  allowed.clear();
});

describe('报工直接编辑', () => {
  it('报工明细将裁片组收起为首个裁片和剩余数量', async () => {
    mocks.price.mockResolvedValueOnce({
      ...scheme,
      lines: [
        {
          ...scheme.lines[0],
          display_name: '床面、侧片',
          counting_mode: 'GROUP',
          cutting_components: [
            { component_identity: 'front', name: '床面', quantity_per_group: 1, unit: '片' },
            { component_identity: 'side', name: '侧片', quantity_per_group: 2, unit: '片' }
          ]
        }
      ]
    });
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    expect(wrapper.get('.cutting-group-cell').text()).toBe('床面+1');
    expect(wrapper.get('[data-testid="quantity-cell"] .el-input-group__append').text()).toBe('套');
    expect(wrapper.get('.wr-work-report-table').text()).not.toContain('侧片');
  });

  it.each(['ArrowDown', 'Enter'])('%s 在本次报工数量列跳到下一行', async key => {
    const report = await mocks.report();
    const firstLine = report.data.lines[0];
    mocks.report.mockResolvedValue({
      ...report,
      data: {
        ...report.data,
        lines: [
          firstLine,
          { ...firstLine, id: 'report-line-2', line_number: 2, scheme_line_id: 'scheme-line-2', quantity: '3.0000' }
        ]
      }
    });
    mocks.price.mockResolvedValue({
      ...scheme,
      lines: [scheme.lines[0], { ...scheme.lines[0], id: 'scheme-line-2', line_number: 2 }]
    });
    const wrapper = mount(WorkReportForm, { attachTo: document.body, global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    const quantities = wrapper.findAll<HTMLInputElement>('[data-testid="quantity-cell"] input');
    expect(quantities).toHaveLength(2);
    quantities[0]!.element.focus();
    await quantities[0]!.trigger('keydown', { key });
    expect(document.activeElement).toBe(quantities[1]!.element);
    await quantities[1]!.trigger('keydown', { key });
    expect(document.activeElement).toBe(quantities[1]!.element);
    expect(mocks.update).not.toHaveBeenCalled();
    expect(quantities.map(input => input.element.value)).toEqual(['2.0000', '3.0000']);
  });

  it.each([
    ['task-1', { production_task_id: 'task-1', workshop_id: 'workshop-1' }],
    ['other-task', { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' }]
  ])('编辑保存时仅保留与当前报工一致的任务范围：%s', async (taskId, expectedQuery) => {
    route.query = { production_task_id: taskId };
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text().includes('保存修改'))!
      .trigger('click');
    await flushPromises();
    expect(mocks.update).toHaveBeenCalledTimes(1);
    expect(mocks.push).toHaveBeenCalledWith({ name: 'work-report-days', query: expectedQuery });
  });

  it('报工负责人写姓名不写登录账号；改原单时仍是当初报工的人', async () => {
    const reporter = async () => {
      const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
      wrappers.push(wrapper);
      await flushPromises();
      return wrapper
        .findAll('.el-form-item')
        .find(item => item.text().includes('报工负责人'))!
        .text();
    };
    expect(await reporter()).toBe('报工负责人负责人');
    route.params = {};
    expect(await reporter()).toBe('报工负责人车间主任');
  });

  it('回填原单并携带 ETag 保存修改', async () => {
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    expect(mocks.report).toHaveBeenCalledWith('report-1');
    expect(mocks.context).toHaveBeenCalledWith('product-1', 'work_report');
    expect(mocks.price).toHaveBeenCalledWith({
      product_line_id: 'line-1',
      schedule_product_id: 'product-1',
      workshop_id: 'workshop-1',
      craft_id: 'craft-1',
      production_date: '2026-09-16'
    });
    expect(wrapper.text()).toContain('编辑报工');
    expect(wrapper.text()).toContain('本次报工');
    expect(wrapper.text()).toContain('订单数量');
    expect(wrapper.text()).toContain('需完成次数');
    expect(wrapper.text()).toContain('累计报工');
    expect(wrapper.text()).not.toContain('当日 / 累计');
    expect(wrapper.find('.wr-work-report-table').text()).toContain('200');
    expect(wrapper.find('.wr-work-report-table').text()).toContain('5');
    expect(wrapper.text()).not.toContain('未配置单位');
    expect(wrapper.find('.el-input-group__append').exists()).toBe(false);
    const quantityInput = wrapper.findAllComponents(ElInput).find(input => input.props('modelValue') === '2.0000')!;
    expect(quantityInput.exists()).toBe(true);
    expect(wrapper.find('.wr-work-report-table').text()).toContain('切管');
    expect(wrapper.findAllComponents(ElSelect).some(select => select.props('modelValue') === 'scheme-line-1')).toBe(
      false
    );

    quantityInput.vm.$emit('update:modelValue', '4.0000');
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text().includes('保存修改'))!
      .trigger('click');
    await flushPromises();

    expect(mocks.update).toHaveBeenCalledWith(
      'report-1',
      expect.objectContaining({
        production_date: '2026-09-16',
        schedule_product_id: 'product-1',
        scheme_id: 'scheme-1',
        scheme_revision: 3,
        lines: [
          {
            scheme_line_id: 'scheme-line-1',
            workshop_employee_id: 'worker-1',
            production_line: null,
            quantity: '4.0000'
          }
        ]
      }),
      '"report-etag"'
    );
    expect(mocks.create).not.toHaveBeenCalled();
    expect(mocks.push).toHaveBeenCalledWith({
      name: 'work-report-days',
      query: { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' }
    });
  });

  it('修改生产日期后使用新日期匹配的方案提交', async () => {
    const nextScheme = {
      ...scheme,
      id: 'scheme-2',
      scheme_number: 'GJ-002',
      version: 2,
      revision: 4,
      lines: [{ ...scheme.lines[0], id: 'scheme-line-2', declared_price: '3.0000' }]
    };
    mocks.price.mockReset();
    mocks.price.mockResolvedValueOnce(scheme).mockResolvedValueOnce(nextScheme);
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    wrapper.findComponent(ElDatePicker).vm.$emit('update:modelValue', '2026-09-17');
    await flushPromises();

    expect(mocks.price).toHaveBeenLastCalledWith({
      product_line_id: 'line-1',
      schedule_product_id: 'product-1',
      workshop_id: 'workshop-1',
      craft_id: 'craft-1',
      production_date: '2026-09-17'
    });
    expect(wrapper.find('.wr-work-report-table').text()).toContain('¥3');
    expect(wrapper.find('[data-testid="report-scope"]').text()).not.toContain('工价方案');
    expect(wrapper.get('.wr-work-report-table tbody').getComponent(ElSelect).props('modelValue')).toEqual(['worker-1']);
    const quantityInput = wrapper.findAllComponents(ElInput).find(input => input.props('modelValue') === '')!;
    quantityInput.vm.$emit('update:modelValue', '2.0000');
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text().includes('保存修改'))!
      .trigger('click');
    await flushPromises();

    expect(mocks.update).toHaveBeenCalledWith(
      'report-1',
      expect.objectContaining({
        production_date: '2026-09-17',
        scheme_id: 'scheme-2',
        scheme_revision: 4,
        lines: [
          {
            scheme_line_id: 'scheme-line-2',
            workshop_employee_id: 'worker-1',
            production_line: null,
            quantity: '2.0000'
          }
        ]
      }),
      '"report-etag"'
    );
  });

  it('完成次数为小数时不提交', async () => {
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    const quantityInput = wrapper.findAllComponents(ElInput).find(input => input.props('modelValue') === '2.0000')!;
    expect(quantityInput.props('inputmode')).toBe('numeric');
    quantityInput.vm.$emit('update:modelValue', '0.5');
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text().includes('保存修改'))!
      .trigger('click');
    await flushPromises();

    expect(mocks.update).not.toHaveBeenCalled();
  });

  it('完成次数超过剩余可报数量时输入框变红并显示当前上限', async () => {
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    const quantityInput = wrapper.findAllComponents(ElInput).find(input => input.props('modelValue') === '2.0000')!;
    quantityInput.vm.$emit('update:modelValue', '198');
    await flushPromises();

    const field = wrapper.find('[data-testid="quantity-cell"]');
    expect(field.classes()).toContain('is-error');
    expect(field.text()).toContain('当前最多可报 197');
  });

  it('金工缺少员工时只提示员工，不出现装配线文案', async () => {
    route.params = {};
    route.query = { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    mocks.price.mockResolvedValue({
      ...scheme,
      lines: scheme.lines.map(line => ({ ...line, last_workshop_employee_id: null }))
    });
    const warning = vi.spyOn(ElMessage, 'warning');
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    const quantityInput = wrapper.findAllComponents(ElInput).find(input => input.props('inputmode') === 'numeric')!;
    quantityInput.vm.$emit('update:modelValue', '1');
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text().includes('提交报工'))!
      .trigger('click');
    await flushPromises();

    expect(warning).toHaveBeenCalledWith('请选择本车间有效员工。');
    expect(warning.mock.calls.flat().join('')).not.toContain('装配线');
    expect(mocks.create).not.toHaveBeenCalled();
  });

  it('新增优先带出全部派工员工，只对改选的名单同步，包含未填数量的人', async () => {
    route.params = {};
    route.query = { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    mocks.context.mockResolvedValueOnce({ ...(await mocks.context()), employees: assemblyEmployees });
    const previous = ['worker-2', 'worker-3'].map(workshop_employee_id => ({
      workshop_employee_id,
      production_line: null
    }));
    mocks.price.mockResolvedValueOnce({
      ...scheme,
      lines: [
        { ...scheme.lines[0], assigned_employees: previous },
        { ...scheme.lines[0], id: 'line-2', assigned_employees: [] }
      ]
    });
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    const rows = wrapper.findAll('.wr-work-report-table tbody .el-table__row');
    expect(rows.map(row => row.getComponent(ElSelect).props('modelValue'))).toEqual([['worker-2', 'worker-3'], []]);
    rows[0]!.getComponent(ElSelect).vm.$emit('update:modelValue', ['worker-1', 'worker-3']);
    await flushPromises();
    await rows[0]!
      .get('[data-testid="quantity-summary"] input, input[data-testid="quantity-summary"]')
      .trigger('click');
    await vi.waitFor(() => expect(document.querySelector('[aria-label="员工甲报工数量"]')).not.toBeNull());
    const quantity = document.querySelector<HTMLInputElement>('[aria-label="员工甲报工数量"]')!;
    await new DOMWrapper(quantity).setValue('1');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '提交报工')!
      .trigger('click');
    await flushPromises();
    expect(mocks.create).toHaveBeenCalledWith(
      expect.objectContaining({
        assignment_changes: [
          {
            scheme_line_id: 'scheme-line-1',
            previous,
            selected: [
              { workshop_employee_id: 'worker-1', production_line: null },
              { workshop_employee_id: 'worker-3', production_line: null }
            ]
          }
        ],
        lines: [
          { scheme_line_id: 'scheme-line-1', workshop_employee_id: 'worker-1', production_line: null, quantity: '1' }
        ]
      })
    );
  });

  it('金工同一工序选两人，逐人填数量并各提交一条', async () => {
    route.params = {};
    route.query = { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    mocks.context.mockResolvedValueOnce({ ...(await mocks.context()), employees: assemblyEmployees });
    const wrapper = mount(WorkReportForm, { attachTo: document.body, global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    const row = wrapper.get('.wr-work-report-table tbody .el-table__row');
    row.getComponent(ElSelect).vm.$emit('update:modelValue', ['worker-1', 'worker-2']);
    await flushPromises();
    await row.get('[data-testid="quantity-summary"] input, input[data-testid="quantity-summary"]').trigger('click');
    const panel = await vi.waitFor(() => {
      const found = document.querySelectorAll<HTMLInputElement>('.wr-report-quantity-popover input');
      expect(found).toHaveLength(2);
      return found;
    });
    await new DOMWrapper(panel[0]!).setValue('30');
    await new DOMWrapper(panel[1]!).setValue('20');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '提交报工')!
      .trigger('click');
    await flushPromises();
    const line = { scheme_line_id: 'scheme-line-1', production_line: null };
    expect(mocks.create).toHaveBeenCalledWith(
      expect.objectContaining({
        lines: [
          { ...line, workshop_employee_id: 'worker-1', quantity: '30' },
          { ...line, workshop_employee_id: 'worker-2', quantity: '20' }
        ]
      })
    );
  });

  it('金工的名称下面写明切割长度，查不到长度的不写', async () => {
    route.params = {};
    route.query = { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    const [line] = scheme.lines;
    mocks.price.mockResolvedValue({
      ...scheme,
      lines: [
        { ...line!, cutting_length_mm: 500 },
        { ...line!, id: 'scheme-line-2', work_item_id: 'work-item-2', cutting_length_mm: null }
      ]
    });
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    expect(wrapper.findAll('.wr-work-report-table .el-table__row')).toHaveLength(2);
    expect(wrapper.findAll('[data-testid="cutting-length"]').map(item => item.text())).toEqual(['切割长度 500 mm']);
  });

  it('从计划带入产品和车间时自动匹配工价方案并生成工序行', async () => {
    route.params = {};
    route.query = { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    expect(mocks.context).toHaveBeenCalledWith('product-1', 'work_report');
    expect(mocks.price).toHaveBeenCalledWith({
      product_line_id: 'line-1',
      schedule_product_id: 'product-1',
      workshop_id: 'workshop-1',
      craft_id: 'craft-1',
      production_date: expect.any(String)
    });
    expect(wrapper.text()).toContain('新增报工');
    expect(wrapper.find('[data-testid="report-scope"]').text()).not.toContain('工价方案');
    expect(wrapper.find('[data-testid="report-scope"]').text()).not.toContain('报工类别');
    expect(wrapper.findAll('.wr-work-report-table .el-table__row')).toHaveLength(1);
    expect(wrapper.text()).not.toContain('添加工序');
    expect(wrapper.find('.wr-work-report-table').text()).not.toContain('删除');
    expect(wrapper.findAllComponents(ElSelect).some(select => select.props('modelValue') === 'scheme-line-1')).toBe(
      false
    );
    const actions = wrapper.get('.wr-report-actions').findAll('button');
    expect(actions.map(item => item.text())).toEqual(['取消', '提交报工']);
    await actions[0].trigger('click');
    expect(mocks.back).toHaveBeenCalledOnce();
  });

  it('新一次报工默认带出同一工作项上次的员工', async () => {
    route.params = {};
    route.query = { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    expect(mocks.price).toHaveBeenCalledWith(expect.objectContaining({ schedule_product_id: 'product-1' }));
    expect(wrapper.get('.wr-work-report-table tbody').getComponent(ElSelect).props('modelValue')).toEqual(['worker-1']);
  });

  it.each(['新增', '编辑'])('金工%s报工将产品颜色与名称分列，按工价行显示三色合计', async mode => {
    if (mode === '新增') {
      route.params = {};
      route.query = { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    }
    const products = [
      { color: '宝兰', material: '', quantity: 40000, unit: '张' },
      { color: '大红', material: '', quantity: 5000, unit: '张' },
      { color: '墨绿', material: '', quantity: 5000, unit: '张' }
    ];
    mocks.price.mockResolvedValueOnce({
      ...scheme,
      lines: [
        {
          ...scheme.lines[0],
          display_name: '交叉管-铁-16',
          source_colors: products.map(item => item.color),
          source_products: products,
          order_quantity: 50000
        }
      ]
    });
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    const table = wrapper.get('.wr-work-report-table');
    const headers = table.findAll('thead th').map(cell => cell.text());
    expect(headers.slice(1, 4)).toEqual(['名称 / 部位', '颜色', '工序']);
    const row = table.get('tbody .el-table__row');
    expect(row.get('td:nth-child(2)').text()).toBe('交叉管-铁-16');
    const colors = row.get('td:nth-child(3) .plan-colors');
    expect(colors.text()).toBe('宝兰+2');
    expect(colors.attributes('aria-label')).toBe('产品颜色，宝兰 40,000 张，大红 5,000 张，墨绿 5,000 张');
    expect(row.findAll('td')[headers.indexOf('订单数量')]!.text()).toBe('50,000 张');
    expect(row.getComponent(ElSelect).props('multiple')).toBe(true);
  });

  it('整套裁剪分列显示颜色和合计订单量，一行多人分填套数且不填装配线', async () => {
    route.params = {};
    route.query = { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    mocks.context.mockResolvedValue({ ...(await mocks.context()), employees: assemblyEmployees });
    mocks.price.mockResolvedValue(cuttingScheme);
    mocks.create.mockResolvedValue({});
    const wrapper = mount(WorkReportForm, { attachTo: document.body, global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    const table = wrapper.get('.wr-work-report-table');
    expect(table.get('thead').text()).toContain('颜色');
    expect(table.text()).not.toContain('装配线');
    const row = table.get('tbody .el-table__row');
    expect(row.get('td:nth-child(2)').text()).toBe('椅面+1');
    const colors = row.get('td:nth-child(3) .plan-colors');
    expect(colors.text()).toBe('红色+1');
    expect(colors.attributes('aria-label')).toBe('产品颜色，红色 1,000 张，蓝色 1,000 张');
    expect(row.text()).toContain('2,000 张');
    const employees = row.getComponent(ElSelect);
    expect(employees.props('multiple')).toBe(true);
    employees.vm.$emit('update:modelValue', ['worker-1', 'worker-2']);
    await flushPromises();
    expect(table.findAll('tbody .el-table__row')).toHaveLength(1);
    const summary = row.get<HTMLInputElement>('input[data-testid="quantity-summary"]');
    await summary.trigger('click', { button: 0 });
    await vi.waitFor(() => expect(document.querySelector('.wr-report-quantity-popover')).not.toBeNull());
    const columns = new DOMWrapper(document.querySelector('.wr-report-quantity-popover')!).findAll(
      '[data-testid="employee-column"]'
    );
    expect(columns.map(column => column.get('strong').text())).toEqual(['员工甲', '员工乙']);
    await columns[0]!.get('input').setValue('300');
    await columns[1]!.get('input').setValue('1800');
    expect(row.text()).toContain('超出 100 套');
    await columns[1]!.get('input').setValue('200');
    expect(summary.element.value).toBe('300 + 200');
    expect(row.text()).toContain('25%');
    expect(row.text()).toContain('¥100');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '提交报工')!
      .trigger('click');
    await flushPromises();
    expect(mocks.create).toHaveBeenCalledWith(
      expect.objectContaining({
        lines: [
          { scheme_line_id: 'scheme-line-1', workshop_employee_id: 'worker-1', production_line: null, quantity: '300' },
          { scheme_line_id: 'scheme-line-1', workshop_employee_id: 'worker-2', production_line: null, quantity: '200' }
        ],
        assignment_changes: [
          {
            scheme_line_id: 'scheme-line-1',
            previous: [],
            selected: [
              { workshop_employee_id: 'worker-1', production_line: null },
              { workshop_employee_id: 'worker-2', production_line: null }
            ]
          }
        ]
      })
    );
  });

  it.each(['SEWING', 'ASSEMBLY'])('%s 整单保留颜色和订单量，车缝单选，装配多人分线', async category => {
    route.params = {};
    route.query = { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    const assembly = category === 'ASSEMBLY';
    const team = ['worker-1', 'worker-2'].map((workshop_employee_id, index) => ({
      workshop_employee_id,
      production_line: assembly ? index + 1 : null
    }));
    mocks.context.mockResolvedValue({ ...(await mocks.context()), employees: assemblyEmployees });
    mocks.price.mockResolvedValue({
      ...cuttingScheme,
      scope_craft: { ...scheme.scope_craft, plan_category: category },
      lines: [
        {
          ...cuttingScheme.lines[0],
          operation_name: assembly ? '上螺丝' : '包边',
          counting_mode: 'PIECE',
          display_name: '座面',
          cutting_components: [],
          assigned_employees: team
        }
      ]
    });
    mocks.create.mockResolvedValue({});
    const wrapper = mount(WorkReportForm, { attachTo: document.body, global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    const table = wrapper.get('.wr-work-report-table');
    expect(table.findAll('tbody .el-table__row')).toHaveLength(1);
    expect(table.get('thead').text().includes('装配线')).toBe(assembly);
    const row = table.get('tbody .el-table__row');
    expect(row.get('td:nth-child(2)').text()).toBe('座面');
    expect(row.get('td:nth-child(3) .plan-colors').text()).toBe('红色+1');
    expect(row.text()).toContain('2,000 张');
    const employee = row.getComponent(ElSelect);
    expect(employee.props('multiple')).toBe(assembly);
    if (!assembly) {
      expect(employee.props('modelValue')).toBe('');
      expect(row.find('[data-testid="quantity-summary"]').exists()).toBe(false);
      employee.vm.$emit('update:modelValue', 'worker-1');
      await row.get('input[inputmode=numeric]').setValue('500');
      employee.vm.$emit('update:modelValue', 'worker-2');
      await flushPromises();
      expect(row.text()).toContain('25%');
      expect(row.text()).toContain('¥100');
      await wrapper
        .findAll('button')
        .find(button => button.text() === '提交报工')!
        .trigger('click');
      await flushPromises();
      expect(mocks.create).toHaveBeenCalledWith(
        expect.objectContaining({
          lines: [
            {
              scheme_line_id: 'scheme-line-1',
              workshop_employee_id: 'worker-2',
              production_line: null,
              quantity: '500'
            }
          ]
        })
      );
      expect(mocks.create.mock.calls[0]![0]).not.toHaveProperty('assignment_changes');
      return;
    }
    await row.get('input[data-testid="quantity-summary"]').trigger('click', { button: 0 });
    await vi.waitFor(() => expect(document.querySelector('.wr-report-quantity-popover')).not.toBeNull());
    const inputs = new DOMWrapper(document.querySelector('.wr-report-quantity-popover')!).findAll('input');
    expect(inputs).toHaveLength(2);
    await inputs[0]!.setValue('300');
    await inputs[1]!.setValue('200');
    expect(row.text()).toContain('25%');
    expect(row.text()).toContain('¥100');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '提交报工')!
      .trigger('click');
    await flushPromises();
    expect(mocks.create).toHaveBeenCalledWith(
      expect.objectContaining({
        lines: team.map((person, i) => ({ scheme_line_id: 'scheme-line-1', ...person, quantity: i ? '200' : '300' }))
      })
    );
  });

  it('车缝多人派工沿用上次唯一在名单内的报工人，旧多人报工只显示一个空的单选框', async () => {
    route.params = {};
    route.query = { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    const team = ['worker-1', 'worker-2'].map(workshop_employee_id => ({
      workshop_employee_id,
      production_line: null
    }));
    mocks.context.mockResolvedValue({ ...(await mocks.context()), employees: assemblyEmployees });
    mocks.price.mockResolvedValue({
      ...scheme,
      scope_craft: { ...scheme.scope_craft, plan_category: 'SEWING' },
      lines: [
        { ...scheme.lines[0], assigned_employees: team, last_employees: [team[1]] },
        { ...scheme.lines[0], id: 'line-2', last_employees: team },
        {
          ...scheme.lines[0],
          id: 'line-3',
          assigned_employees: team,
          last_employees: [{ workshop_employee_id: 'worker-3', production_line: null }]
        }
      ]
    });
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    const rows = wrapper.findAll('.wr-work-report-table tbody .el-table__row');
    expect(rows.map(row => row.getComponent(ElSelect).props('modelValue'))).toEqual(['worker-2', '', '']);
  });

  it('编辑旧车缝报工按人逐行单选，保存不丢原有明细', async () => {
    const report = await mocks.report();
    const original = report.data.lines[0];
    mocks.report.mockResolvedValue({
      ...report,
      data: {
        ...report.data,
        lines: [
          { ...original, quantity: '3' },
          { ...original, id: 'report-line-2', workshop_employee_id: 'worker-2', employee_name: '员工乙', quantity: '2' }
        ]
      }
    });
    mocks.context.mockResolvedValue({ ...(await mocks.context()), employees: assemblyEmployees });
    mocks.price.mockResolvedValue({ ...scheme, scope_craft: { ...scheme.scope_craft, plan_category: 'SEWING' } });
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    const rows = wrapper.findAll('.wr-work-report-table tbody .el-table__row');
    expect(rows.map(row => row.getComponent(ElSelect).props('multiple'))).toEqual([false, false]);
    await rows[0]!.get('input[inputmode=numeric]').setValue('4');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '保存修改')!
      .trigger('click');
    await flushPromises();
    expect(mocks.update).toHaveBeenCalledWith(
      'report-1',
      expect.objectContaining({
        lines: [
          expect.objectContaining({ workshop_employee_id: 'worker-1', quantity: '4' }),
          expect.objectContaining({ workshop_employee_id: 'worker-2', quantity: '2' })
        ]
      }),
      '"report-etag"'
    );
  });

  it('编辑整套裁剪时合并回显两人，进度不重复计算原报工量', async () => {
    const report = await mocks.report();
    const original = report.data.lines[0];
    mocks.report.mockResolvedValue({
      ...report,
      data: {
        ...report.data,
        lines: [
          { ...original, quantity: '300.0000' },
          {
            ...original,
            id: 'report-line-2',
            workshop_employee_id: 'worker-2',
            employee_name: '员工乙',
            quantity: '200.0000'
          }
        ]
      }
    });
    mocks.context.mockResolvedValue({ ...(await mocks.context()), employees: assemblyEmployees });
    mocks.price.mockResolvedValue({
      ...cuttingScheme,
      lines: [{ ...cuttingScheme.lines[0], cumulative_quantity: '500.0000' }]
    });
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    const rows = wrapper.findAll('.wr-work-report-table tbody .el-table__row');
    expect(rows).toHaveLength(1);
    expect(rows[0]!.getComponent(ElSelect).props('modelValue')).toEqual(['worker-1', 'worker-2']);
    expect(rows[0]!.get<HTMLInputElement>('input[data-testid="quantity-summary"]').element.value).toBe('300 + 200');
    expect(rows[0]!.text()).toContain('25%');
    expect(rows[0]!.text()).toContain('¥100');
  });

  it('按片裁剪也可多选员工，来源产品同色时数量相加且不显示多色角标', async () => {
    mocks.price.mockResolvedValue({
      ...cuttingScheme,
      lines: [
        {
          ...scheme.lines[0],
          source_products: cuttingScheme.lines[0]!.source_products.map(item => ({ ...item, color: '红色' }))
        }
      ]
    });
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();
    const row = wrapper.get('.wr-work-report-table tbody .el-table__row');
    expect(row.getComponent(ElSelect).props('multiple')).toBe(true);
    expect(row.get('.plan-colors').text()).toBe('红色');
    expect(row.get('.plan-colors').attributes('aria-label')).toContain('红色 2,000 张');
  });

  it('装配同一工序多选员工，浮层逐人填写并提交独立明细', async () => {
    route.params = {};
    route.query = {
      schedule_product_id: 'product-1',
      workshop_id: 'workshop-1',
      craft_id: 'craft-1',
      plan_category: 'ASSEMBLY'
    };
    mocks.price.mockResolvedValue({
      ...scheme,
      lines: [
        {
          ...scheme.lines[0],
          required_quantity: '1300.0000',
          cumulative_quantity: '0.0000',
          declared_price: '2.0000',
          last_employees: [{ workshop_employee_id: 'worker-1', production_line: 1 }]
        }
      ]
    });
    const context = await mocks.context();
    mocks.context.mockResolvedValue({ ...context, employees: assemblyEmployees });
    mocks.create.mockResolvedValue({});
    const wrapper = mount(WorkReportForm, { attachTo: document.body, global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    const row = wrapper.get('.wr-work-report-table tbody .el-table__row');
    const employees = row.getComponent(ElSelect);
    expect(employees.props('multiple')).toBe(true);
    expect(employees.props('modelValue')).toEqual(['worker-1']);
    expect(employees.props('collapseTags')).toBe(true);
    await row.get('input[inputmode=numeric]').setValue('300');
    employees.vm.$emit('update:modelValue', ['worker-1', 'worker-2', 'worker-3']);
    await flushPromises();

    expect(wrapper.findAll('.wr-work-report-table tbody .el-table__row')).toHaveLength(1);
    expect(row.text()).toContain('切管');
    expect(row.text()).not.toContain('加员工');
    await row.get('[aria-label="调整员工装配线"]').trigger('click', { button: 0 });
    await vi.waitFor(() => expect(document.querySelector('.wr-report-assembly-line-popover')).not.toBeNull());
    const linePopover = new DOMWrapper(document.querySelector('.wr-report-assembly-line-popover')!);
    const assemblyLineInputs = linePopover.findAll<HTMLSelectElement>('select');
    expect(assemblyLineInputs[0]!.element.value).toBe('1');
    await assemblyLineInputs[1]!.setValue('2');
    await assemblyLineInputs[2]!.setValue('3');

    const summary = row.get<HTMLInputElement>('input[data-testid="quantity-summary"]');
    await summary.trigger('click', { button: 0 });
    await vi.waitFor(() => expect(document.querySelector('.wr-report-quantity-popover')).not.toBeNull());
    const popover = new DOMWrapper(document.querySelector('.wr-report-quantity-popover')!);
    const columns = popover.findAll('[data-testid="employee-column"]');
    expect(columns.map(column => column.get('strong').text())).toEqual(['员工甲', '员工乙', '员工丙']);
    expect(columns[0]!.get<HTMLInputElement>('input').element.value).toBe('300');
    expect(popover.findAll('select')).toHaveLength(0);
    await columns[0]!.get('input').trigger('keydown', { key: 'Enter' });
    expect(document.activeElement).toBe(columns[1]!.get('input').element);
    await columns[1]!.get('input').setValue('400');
    await columns[1]!.get('input').trigger('keydown', { key: 'ArrowDown' });
    expect(document.activeElement).toBe(columns[2]!.get('input').element);
    await columns[2]!.get('input').setValue('700');
    expect(row.text()).toContain('超出 100 次');

    await columns[2]!.get('input').setValue('500');
    expect(summary.element.value).toBe('300 + 400 + 500');
    expect(row.text()).toContain('¥2400');
    expect(row.text()).not.toContain('超出');
    const submit = wrapper.findAll('button').find(button => button.text() === '提交报工')!;
    await submit.trigger('click');
    await flushPromises();

    expect(mocks.create).toHaveBeenCalledWith(
      expect.objectContaining({
        lines: [
          { scheme_line_id: 'scheme-line-1', workshop_employee_id: 'worker-1', production_line: 1, quantity: '300' },
          { scheme_line_id: 'scheme-line-1', workshop_employee_id: 'worker-2', production_line: 2, quantity: '400' },
          { scheme_line_id: 'scheme-line-1', workshop_employee_id: 'worker-3', production_line: 3, quantity: '500' }
        ]
      })
    );
  });

  it('统一装配线同步当前工序和随后选中的员工', async () => {
    route.params = {};
    route.query = {
      schedule_product_id: 'product-1',
      workshop_id: 'workshop-1',
      craft_id: 'craft-1',
      plan_category: 'ASSEMBLY'
    };
    const context = await mocks.context();
    mocks.context.mockResolvedValue({ ...context, employees: assemblyEmployees });
    mocks.price.mockResolvedValue({
      ...scheme,
      lines: [
        { ...scheme.lines[0], last_employees: [{ workshop_employee_id: 'worker-1', production_line: 1 }] },
        {
          ...scheme.lines[0],
          id: 'scheme-line-2',
          work_item_id: 'work-item-2',
          last_employees: [{ workshop_employee_id: 'worker-2', production_line: 3 }]
        }
      ]
    });
    mocks.create.mockResolvedValue({});
    const wrapper = mount(WorkReportForm, { attachTo: document.body, global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    const bulkSelect = wrapper.get('[data-testid="assembly-line-header"]').getComponent(ElSelect);
    const [first, second] = wrapper.findAll('.wr-work-report-table tbody .el-table__row');
    expect(bulkSelect.props('modelValue')).toBeNull();
    await first!.get('input[inputmode=numeric]').setValue('4');
    await second!.get('input[inputmode=numeric]').setValue('6');
    bulkSelect.vm.$emit('update:modelValue', 2);
    first!.getComponent(ElSelect).vm.$emit('update:modelValue', ['worker-1', 'worker-3']);
    await flushPromises();

    expect(bulkSelect.props('modelValue')).toBe(2);
    expect(second!.findAllComponents(ElSelect)[1]!.props('modelValue')).toBe(2);
    await first!.get('[aria-label="调整员工装配线"]').trigger('click', { button: 0 });
    await vi.waitFor(() => expect(document.querySelector('.wr-report-assembly-line-popover')).not.toBeNull());
    const linePopover = new DOMWrapper(document.querySelector('.wr-report-assembly-line-popover')!);
    const lines = linePopover.findAll<HTMLSelectElement>('select');
    expect(lines.map(line => line.element.value)).toEqual(['2', '2']);
    await lines[1]!.setValue('3');
    expect(bulkSelect.props('modelValue')).toBeNull();
    bulkSelect.vm.$emit('update:modelValue', 2);

    await first!.get('input[data-testid="quantity-summary"]').trigger('click', { button: 0 });
    await vi.waitFor(() => expect(document.querySelector('.wr-report-quantity-popover')).not.toBeNull());
    const popover = new DOMWrapper(document.querySelector('.wr-report-quantity-popover')!);
    await popover.get('input[aria-label="员工丙报工数量"]').setValue('8');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '提交报工')!
      .trigger('click');
    await flushPromises();

    expect(mocks.create).toHaveBeenCalledWith(
      expect.objectContaining({
        lines: [
          { scheme_line_id: 'scheme-line-1', workshop_employee_id: 'worker-1', production_line: 2, quantity: '4' },
          { scheme_line_id: 'scheme-line-1', workshop_employee_id: 'worker-3', production_line: 2, quantity: '8' },
          { scheme_line_id: 'scheme-line-2', workshop_employee_id: 'worker-2', production_line: 2, quantity: '6' }
        ]
      })
    );
  });

  it('编辑旧装配报工保留同一员工在不同装配线的历史明细', async () => {
    const context = await mocks.context();
    mocks.context.mockResolvedValue({
      ...context,
      employees: assemblyEmployees,
      crafts: [{ ...context.crafts[0], plan_category: 'ASSEMBLY' }]
    });
    const report = await mocks.report();
    const first = { ...report.data.lines[0], production_line: 1 };
    mocks.report.mockResolvedValue({
      ...report,
      data: {
        ...report.data,
        lines: [
          first,
          { ...first, id: 'report-line-2', line_number: 2, production_line: 2, quantity: '3.0000' },
          {
            ...first,
            id: 'report-line-3',
            line_number: 3,
            workshop_employee_id: 'worker-2',
            employee_name: '员工乙',
            production_line: 3,
            quantity: '5.0000'
          }
        ]
      }
    });
    const wrapper = mount(WorkReportForm, { attachTo: document.body, global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    const summary = wrapper.get<HTMLInputElement>('input[data-testid="quantity-summary"]');
    expect(summary.element.value).toBe('2 + 3 + 5');
    await summary.trigger('click', { button: 0 });
    await vi.waitFor(() => expect(document.querySelector('.wr-report-quantity-popover')).not.toBeNull());
    const popover = new DOMWrapper(document.querySelector('.wr-report-quantity-popover')!);
    const columns = popover.findAll('[data-testid="employee-column"]');
    expect(columns.map(column => column.get('strong').text())).toEqual(['员工甲', '员工乙']);
    expect(columns[0]!.findAll('input')).toHaveLength(2);
    await columns[0]!.findAll('input')[1]!.setValue('4');
    await wrapper
      .findAll('button')
      .find(button => button.text() === '保存修改')!
      .trigger('click');
    await flushPromises();

    expect(mocks.update).toHaveBeenCalledWith(
      'report-1',
      expect.objectContaining({
        lines: [
          { scheme_line_id: 'scheme-line-1', workshop_employee_id: 'worker-1', production_line: 1, quantity: '2.0000' },
          { scheme_line_id: 'scheme-line-1', workshop_employee_id: 'worker-1', production_line: 2, quantity: '4' },
          { scheme_line_id: 'scheme-line-1', workshop_employee_id: 'worker-2', production_line: 3, quantity: '5.0000' }
        ]
      }),
      '"report-etag"'
    );
  });

  it('本次数量为空或零的行不校验员工且不提交', async () => {
    route.params = {};
    route.query = { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    const schemeWithSkippedLines = {
      ...scheme,
      lines: [
        { ...scheme.lines[0], id: 'scheme-line-1', work_item_id: 'work-item-1', last_workshop_employee_id: 'worker-1' },
        {
          ...scheme.lines[0],
          id: 'scheme-line-2',
          work_item_id: 'work-item-2',
          operation_name: '打磨',
          last_workshop_employee_id: null
        },
        {
          ...scheme.lines[0],
          id: 'scheme-line-3',
          work_item_id: 'work-item-3',
          operation_name: '冲孔',
          last_workshop_employee_id: null
        }
      ]
    };
    mocks.price.mockResolvedValue(schemeWithSkippedLines);
    mocks.create.mockResolvedValue({});
    const warning = vi.spyOn(ElMessage, 'warning');
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    const quantityInputs = wrapper.findAllComponents(ElInput).filter(input => input.props('inputmode') === 'numeric');
    quantityInputs[0]!.vm.$emit('update:modelValue', '2');
    quantityInputs[1]!.vm.$emit('update:modelValue', '0');
    quantityInputs[2]!.vm.$emit('update:modelValue', '');
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text().includes('提交报工'))!
      .trigger('click');
    await flushPromises();

    expect(warning).not.toHaveBeenCalledWith('请选择员工。');
    expect(warning).not.toHaveBeenCalledWith('请输入正整数完成次数。');
    expect(mocks.create).toHaveBeenCalledWith(
      expect.objectContaining({
        lines: [
          { scheme_line_id: 'scheme-line-1', workshop_employee_id: 'worker-1', production_line: null, quantity: '2' }
        ]
      })
    );
  });

  it('完成计划确认弹窗使用报工规范主按钮', async () => {
    const confirm = vi
      .spyOn(ElMessageBox, 'confirm')
      .mockResolvedValue('confirm' as Awaited<ReturnType<typeof ElMessageBox.confirm>>);
    const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
    wrappers.push(wrapper);
    await flushPromises();

    const quantityInput = wrapper.findAllComponents(ElInput).find(input => input.props('modelValue') === '2.0000')!;
    quantityInput.vm.$emit('update:modelValue', '197');
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text().includes('保存修改'))!
      .trigger('click');
    await flushPromises();

    expect(confirm).toHaveBeenCalledWith(
      expect.any(String),
      '确认完成生产计划',
      expect.objectContaining({
        confirmButtonText: '确认完成并提交',
        cancelButtonText: '取消',
        customClass: 'wr-confirm-message-box'
      })
    );
    confirm.mockRestore();
  });

  it('员工管理弹窗只管当前车间，没有权限时不显示入口', async () => {
    route.params = {};
    route.query = { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' };
    const open = async () => {
      const wrapper = mount(WorkReportForm, {
        attachTo: document.body,
        global: { plugins: [ElementPlus], stubs: { WorkshopEmployeeRoster: true } }
      });
      wrappers.push(wrapper);
      await flushPromises();
      return { wrapper, entry: wrapper.findAll('button').find(button => button.text() === '员工管理') };
    };
    expect((await open()).entry).toBeUndefined();

    allowed.add('workshop_config.view_workshopemployee');
    const { wrapper, entry } = await open();
    await entry!.trigger('click');
    await flushPromises();
    expect(wrapper.findComponent(EmployeeRoster).props('lockedWorkshop')).toBe('workshop-1');
  });

  describe('提交规则', () => {
    async function openNew(line: Record<string, unknown> = {}) {
      route.params = {};
      route.query = { schedule_product_id: 'product-1', workshop_id: 'workshop-1', craft_id: 'craft-1' };
      mocks.price.mockResolvedValue({ ...scheme, lines: [{ ...scheme.lines[0], ...line }] });
      const wrapper = mount(WorkReportForm, { global: { plugins: [ElementPlus] } });
      wrappers.push(wrapper);
      await flushPromises();
      const submit = async () => {
        await wrapper
          .findAll('button')
          .find(item => item.text() === '提交报工')!
          .trigger('click');
        await flushPromises();
      };
      const fill = (value: string) => wrapper.get('input[aria-label="本次报工数量"]').setValue(value);
      return { wrapper, submit, fill };
    }

    it('内容没变的重试沿用同一请求号，改了数量才换新的', async () => {
      const { submit, fill } = await openNew();
      mocks.create.mockRejectedValueOnce(new Error('timeout')).mockRejectedValueOnce(new Error('timeout'));
      mocks.create.mockResolvedValueOnce({});
      await fill('2');
      await submit();
      await submit();
      await fill('3');
      await submit();
      const ids = mocks.create.mock.calls.map(([payload]) => payload.client_request_id);
      expect(ids[0]).toBe(ids[1]);
      expect(ids[2]).not.toBe(ids[0]);
      expect(mocks.push).toHaveBeenCalledOnce();
    });

    it.each([
      [{}, '', '请至少填写一项大于 0 的本次报工数量。'],
      [{}, '1.5', '请输入正整数完成次数。'],
      [{}, '196', '本次合计 196 次，超出 1 次。'],
      [{ required_quantity: null }, '1', '工价方案缺少需完成次数，请先变更并重新批准。']
    ])('不合规时说明原因且不提交：%j 填“%s”', async (line, quantity, message) => {
      const warning = vi.spyOn(ElMessage, 'warning');
      const { submit, fill } = await openNew(line);
      await fill(quantity);
      await submit();
      expect(warning).toHaveBeenLastCalledWith(message);
      expect(mocks.create).not.toHaveBeenCalled();
    });

    it('工费先按每条明细四舍五入到分，再合计', async () => {
      const { wrapper, fill } = await openNew({ declared_price: '0.3350' });
      expect(wrapper.get('[data-testid="report-total"]').text()).toBe('¥0');
      await fill('3');
      expect(wrapper.get('[data-testid="report-total"]').text()).toBe('¥1.01');
    });

    it('达到全部需完成次数时须确认，取消则不提交', async () => {
      const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
      const { submit, fill } = await openNew();
      await fill('195');
      await submit();
      expect(confirm).toHaveBeenCalledOnce();
      expect(mocks.create).not.toHaveBeenCalled();
      confirm.mockRestore();
    });
  });
});
