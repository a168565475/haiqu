import { flushPromises } from '@vue/test-utils';
import { ElMessageBox, type MessageBoxData } from 'element-plus';
import { AxiosError } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/productionTasks';
import { mountFormPage } from '@/test/form-page';
import ProductImage from '@/components/products/ProductImage.vue';
import ProductionTaskDetailView from '@/views/production/task-detail/index.vue';
import PmcDialog from './modules/pmc-dialog.vue';

const permissionState = vi.hoisted(() => ({ allowed: true }));
const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock('vue-router', () => ({ useRoute: () => ({ params: { taskId: 'one' } }), useRouter: () => router }));
vi.mock('@/stores/auth', () => ({
  useAuthStore: () => ({ hasPermission: () => permissionState.allowed, moduleCan: () => permissionState.allowed })
}));
vi.mock('@/api/productionTasks', async original => ({
  ...(await original<typeof import('@/api/productionTasks')>()),
  fetchProductionTask: vi.fn(),
  fetchProductionTaskOptions: vi.fn(),
  decideProductionTaskByPmc: vi.fn(),
  holdProductionTask: vi.fn(),
  transitionProductionTask: vi.fn(),
  cancelProductionTask: vi.fn(),
  finishProductionTask: vi.fn()
}));

type Wrapper = ReturnType<typeof mountFormPage>;
type PmcVm = {
  form: Record<string, any>;
  decide: () => Promise<void>;
  loadOptions: () => Promise<void>;
  optionsLoading: boolean;
  optionsError: string;
  options: unknown;
};
const pmcOf = (wrapper: Wrapper) => wrapper.getComponent(PmcDialog).vm as unknown as PmcVm;
const openPmc = (wrapper: Wrapper, label: '退回修改' | 'PMC 确认通过') =>
  wrapper
    .findAll('button')
    .find(button => button.text() === label)!
    .trigger('click');
const failed = (message: string) =>
  new AxiosError('400', 'ERR_BAD_REQUEST', undefined, undefined, {
    status: 400,
    data: { error: { message } }
  } as never);

describe('生产任务详情按需选项', () => {
  it.each([
    ['READY', 'production_tasks.start_productiontask', '开始生产'],
    ['IN_PRODUCTION', 'access_control.cancel_productiontask', '取消任务']
  ] as const)('%s 只显示授权生命周期动作，携带原因和版本', async (status, permission, label) => {
    const response = await api.fetchProductionTask('one');
    vi.mocked(api.fetchProductionTask).mockResolvedValue({
      ...response,
      data: { ...response.data, status, allowed_permissions: [permission], allowed_update_fields: [] }
    });
    vi.mocked(api.transitionProductionTask).mockResolvedValue(response);
    vi.mocked(api.cancelProductionTask).mockResolvedValue(response);
    const prompt = vi
      .spyOn(ElMessageBox, 'prompt')
      .mockResolvedValue({ value: '  已确认原因  ', action: 'confirm' } as MessageBoxData);
    const wrapper = mountFormPage(ProductionTaskDetailView);
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text() === label)!
      .trigger('click');
    await flushPromises();
    if (status === 'READY')
      expect(api.transitionProductionTask).toHaveBeenCalledWith('one', 'start', 'v1', {
        start_waiver_reason: '已确认原因'
      });
    else expect(api.cancelProductionTask).toHaveBeenCalledWith('one', '已确认原因', 'v1');
    prompt.mockRestore();
    wrapper.unmount();
  });
  it('关联销售任务完结进入现有数量和批次窗口，不发送缺项请求', async () => {
    const response = await api.fetchProductionTask('one');
    vi.mocked(api.fetchProductionTask).mockResolvedValue({
      ...response,
      data: {
        ...response.data,
        status: 'IN_PRODUCTION',
        sales_order_id: 'sales',
        allowed_permissions: ['access_control.finish_productiontask'],
        allowed_update_fields: []
      }
    });
    const wrapper = mountFormPage(ProductionTaskDetailView);
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text() === '完成生产')!
      .trigger('click');
    await flushPromises();
    expect(router.push).toHaveBeenCalledWith({ name: 'production-tasks', query: { finish: 'one' } });
    expect(api.finishProductionTask).not.toHaveBeenCalled();
    wrapper.unmount();
  });
  it.each([
    ['READY', 'pause', '暂停任务'],
    ['PAUSED', 'resume', '恢复任务']
  ] as const)('%s 按对象权限显示%s，原因和 ETag 随动作提交', async (status, action, label) => {
    const response = await api.fetchProductionTask('one');
    vi.mocked(api.fetchProductionTask).mockResolvedValue({
      ...response,
      data: {
        ...response.data,
        status,
        allowed_permissions: [`access_control.${action}_productiontask`],
        allowed_update_fields: []
      }
    });
    vi.mocked(api.holdProductionTask).mockResolvedValue(response);
    const prompt = vi
      .spyOn(ElMessageBox, 'prompt')
      .mockResolvedValue({ value: '  调整计划  ', action: 'confirm' } as MessageBoxData);
    const wrapper = mountFormPage(ProductionTaskDetailView);
    await flushPromises();
    await wrapper
      .findAll('button')
      .find(button => button.text() === label)!
      .trigger('click');
    await flushPromises();
    expect(api.holdProductionTask).toHaveBeenCalledWith('one', action, '调整计划', 'v1');
    prompt.mockRestore();
    wrapper.unmount();
  });
  it('对象权限覆盖全局权限，当前任务不可确认时不打开确认窗口', async () => {
    const response = await api.fetchProductionTask('one');
    vi.mocked(api.fetchProductionTask).mockResolvedValue({
      ...response,
      data: { ...response.data, allowed_permissions: [] }
    });
    const wrapper = mountFormPage(ProductionTaskDetailView);
    await flushPromises();
    expect(api.fetchProductionTaskOptions).not.toHaveBeenCalled();
    expect(wrapper.findAll('header button').map(button => button.text())).toEqual(['返回']);
    wrapper.unmount();
  });
  it('PMC 确认只携带计划字段，不携带只读财务与任务信息', async () => {
    const response = await api.fetchProductionTask('one');
    vi.mocked(api.fetchProductionTask).mockResolvedValue({
      ...response,
      data: {
        ...response.data,
        allowed_permissions: ['production_tasks.confirm_productiontask'],
        allowed_update_fields: ['planned_start_date', 'planned_end_date', 'production_priority', 'follower_ids']
      }
    });
    vi.mocked(api.fetchProductionTaskOptions).mockResolvedValue({ employees: [] } as never);
    vi.mocked(api.decideProductionTaskByPmc).mockResolvedValue(response);
    const wrapper = mountFormPage(ProductionTaskDetailView);
    await flushPromises();
    await openPmc(wrapper, 'PMC 确认通过');
    await flushPromises();
    Object.assign(pmcOf(wrapper).form, {
      planned_start_date: '2026-11-03',
      planned_end_date: '2026-11-04',
      production_priority: 'HIGH',
      follower_ids: ['follower'],
      tax_rate: 99,
      delivery_date: ''
    });
    await pmcOf(wrapper).decide();
    expect(api.decideProductionTaskByPmc).toHaveBeenCalledWith(
      'one',
      {
        decision: 'CONFIRM',
        planned_start_date: '2026-11-03',
        planned_end_date: '2026-11-04',
        production_priority: 'HIGH',
        follower_ids: ['follower']
      },
      'v1'
    );
    wrapper.unmount();
  });
  beforeEach(() => {
    vi.clearAllMocks();
    permissionState.allowed = true;
    vi.mocked(api.fetchProductionTask).mockResolvedValue({
      data: {
        id: 'one',
        task_number: 'PROD-ONE',
        status: 'PENDING_VALIDATION',
        salesperson: { display_name: '业务员' },
        products: [],
        followers: [],
        delivery_batches: [],
        current_boms: [],
        audit_timeline: []
      },
      etag: 'v1'
    } as never);
  });
  it.each([
    ['PENDING_CONFIRMATION', 'ORDER_COMPLETED', true, false, false],
    ['VERIFIED', 'ORDER_PURCHASING', true, true, true],
    ['VERIFIED', 'NOT_STARTED', true, true, true],
    ['VERIFIED', 'ORDER_COMPLETED', false, true, false],
    ['VERIFIED', 'ORDER_COMPLETED', true, true, true],
    ['PARTIAL', 'NOT_STARTED', true, true, true],
    ['PARTIAL', 'ORDER_COMPLETED', true, false, false],
    ['VERIFIED', 'ORDER_COMPLETED', true, false, false]
  ])(
    '排产按钮遵守 BOM=%s、采购=%s、权限=%s 和存在已确认产品=%s',
    async (bomStatus, purchaseStatus, allowed, hasConfirmedProduct, visible) => {
      permissionState.allowed = Boolean(allowed);
      vi.mocked(api.fetchProductionTask).mockResolvedValue({
        data: {
          id: 'one',
          task_number: 'HT26201',
          status: 'READY',
          bom_status: bomStatus,
          purchase_status: purchaseStatus,
          has_confirmed_bom_product: hasConfirmedProduct,
          salesperson: { display_name: '业务员' },
          products: [],
          followers: [],
          current_boms: [],
          audit_timeline: []
        },
        etag: 'v1'
      } as never);
      const wrapper = mountFormPage(ProductionTaskDetailView);
      await flushPromises();
      expect(wrapper.findAll('button').some(button => button.text() === '计划排产')).toBe(visible);
      wrapper.unmount();
    }
  );
  it('有要求的产品直接展开，头部显示人民币合计和分单位数量', async () => {
    const product = {
      id: 'first',
      product_name: '露营椅',
      quantity: 2,
      unit_name: '把',
      local_unit_price: '12.5000',
      local_total_amount: '25.0000',
      packaging_method: '独立包装',
      special_requirements: '保留备注'
    };
    vi.mocked(api.fetchProductionTask).mockResolvedValue({
      data: {
        id: 'one',
        task_number: 'HT26201',
        status: 'READY',
        salesperson: { display_name: '业务员' },
        followers: [],
        current_boms: [],
        audit_timeline: [],
        products: [
          product,
          {
            ...product,
            id: 'second',
            product_name: '折叠桌',
            quantity: 3,
            unit_name: '张',
            local_total_amount: '37.5000'
          }
        ]
      },
      etag: 'v1'
    } as never);
    const wrapper = mountFormPage(ProductionTaskDetailView);
    await flushPromises();
    expect(wrapper.findAll('[aria-label="生产产品"] tr.el-table__row')).toHaveLength(2);
    expect(wrapper.get('header').text()).toContain('62.5');
    expect(wrapper.get('header').text()).toContain('2 把 / 3 张');
    expect(wrapper.get('[aria-label="生产产品"]').text().split('独立包装')).toHaveLength(3);
    expect(wrapper.get('[aria-label="生产产品"]').text()).toContain('保留备注');
    wrapper.unmount();
  });

  it('没有产品时明确显示空表', async () => {
    const wrapper = mountFormPage(ProductionTaskDetailView);
    await flushPromises();
    expect(wrapper.get('[aria-label="生产产品"]').text()).toContain('暂无产品明细');
    wrapper.unmount();
  });
  it('读取失败显示错误与重试，成功后再显示真实返回资料', async () => {
    const response = await api.fetchProductionTask('one');
    vi.mocked(api.fetchProductionTask).mockRejectedValueOnce(failed('无权查看或单据不存在'));
    const wrapper = mountFormPage(ProductionTaskDetailView);
    await flushPromises();
    expect(wrapper.text()).toContain('无权查看或单据不存在');
    expect(wrapper.find('[aria-label="生产任务单详情"]').exists()).toBe(false);
    vi.mocked(api.fetchProductionTask).mockResolvedValueOnce(response);
    await wrapper
      .findAll('button')
      .find(button => button.text() === '重新加载')!
      .trigger('click');
    await flushPromises();
    expect(wrapper.text()).not.toContain('无权查看或单据不存在');
    expect(wrapper.get('h1').text()).toContain('PROD-ONE');
    wrapper.unmount();
  });
  it('详情未返回时显示加载提示，不显示金额占位结果', async () => {
    vi.mocked(api.fetchProductionTask).mockReturnValue(new Promise(() => {}));
    const wrapper = mountFormPage(ProductionTaskDetailView);
    expect(wrapper.find('[aria-busy="true"]').exists()).toBe(true);
    expect(wrapper.text()).not.toContain('¥');
    wrapper.unmount();
  });
  it.each(['DRAFT', 'PENDING_VALIDATION', 'READY', 'IN_PRODUCTION'])(
    '无操作权限的 %s 仍可阅读但不显示写入动作',
    async status => {
      permissionState.allowed = false;
      const response = await api.fetchProductionTask('one');
      vi.mocked(api.fetchProductionTask).mockResolvedValue({
        ...response,
        data: { ...response.data, status }
      } as never);
      const wrapper = mountFormPage(ProductionTaskDetailView);
      await flushPromises();
      expect(wrapper.findAll('header button').map(button => button.text())).toEqual(['返回']);
      expect(wrapper.find('[aria-label="生产产品"]').exists()).toBe(true);
      wrapper.unmount();
    }
  );
  it.each([
    ['READY', '已接单', 2],
    ['PAUSED', '已暂停', 4],
    ['CANCELLED', '已取消', 0],
    ['COMPLETED', '已完成', 4]
  ])('交接进度保留 %s 的当前节点和已完成节点', async (status, label, completed) => {
    vi.mocked(api.fetchProductionTask).mockResolvedValue({
      data: {
        id: 'one',
        task_number: 'HT26199',
        status,
        salesperson: { display_name: '业务员' },
        products: [],
        followers: [],
        delivery_batches: [],
        current_boms: [],
        audit_timeline: []
      },
      etag: 'v1'
    } as never);
    const wrapper = mountFormPage(ProductionTaskDetailView);
    await flushPromises();
    expect(wrapper.get('[aria-label="生产进度"] .is-current > span').text()).toBe(label);
    expect(wrapper.findAll('[aria-label="生产进度"] .is-done')).toHaveLength(Number(completed));
    wrapper.unmount();
  });
  it('首屏不读取选项，确认窗口加载失败可重试，未就绪不能提交', async () => {
    const wrapper = mountFormPage(ProductionTaskDetailView);
    await flushPromises();
    expect(api.fetchProductionTaskOptions).not.toHaveBeenCalled();
    const vm = pmcOf(wrapper);
    await openPmc(wrapper, '退回修改');
    expect(api.fetchProductionTaskOptions).not.toHaveBeenCalled();
    let fail!: (reason: Error) => void;
    vi.mocked(api.fetchProductionTaskOptions).mockImplementationOnce(
      () =>
        new Promise((_, reject) => {
          fail = reject;
        })
    );
    await openPmc(wrapper, 'PMC 确认通过');
    expect(vm.optionsLoading).toBe(true);
    await vm.decide();
    expect(api.decideProductionTaskByPmc).not.toHaveBeenCalled();
    fail(failed('选项加载失败'));
    await flushPromises();
    expect(vm.optionsError).toBe('选项加载失败');
    await vm.decide();
    expect(api.decideProductionTaskByPmc).not.toHaveBeenCalled();
    vi.mocked(api.fetchProductionTaskOptions).mockResolvedValueOnce({ employees: [] } as never);
    await vm.loadOptions();
    expect(vm.optionsError).toBe('');
    expect(vm.options).toEqual({ employees: [] });
    wrapper.unmount();
  });
  it('详情保留服务端返回的未关联产品类别与手工快照', async () => {
    const task = {
      id: 'manual',
      task_number: 'HT26201',
      status: 'DRAFT',
      salesperson: { display_name: '业务员' },
      followers: [],
      delivery_batches: [],
      current_boms: [],
      audit_timeline: [],
      products: [
        {
          id: 'line',
          product_id: null,
          product_category_id: 'real-category',
          customer_product_name: '定制面板',
          customer_specification: '100×200',
          customer_color: '自由文本红',
          product_name: '定制面板',
          specification: '100×200',
          color_name: '自由文本红',
          color_code: '',
          quantity: 3,
          unit_name: '张',
          currency_code: 'CNY',
          unit_price: '12.3456',
          total_amount: '37.0368',
          local_unit_price: '12.3456',
          local_total_amount: '37.0368',
          exchange_rate: '1.00000000',
          packaging_method: '',
          special_requirements: '',
          details: [],
          images: [
            { id: 'uploaded-file', name: '真实产品.png' },
            { id: 'second-file', name: '产品背面.png' }
          ]
        }
      ]
    };
    vi.mocked(api.fetchProductionTask).mockResolvedValue({ data: task, etag: 'v1' } as never);
    const wrapper = mountFormPage(ProductionTaskDetailView);
    await flushPromises();
    const page = wrapper.vm as unknown as {
      task: { products: Array<{ product_category_id: string; product_id: string | null }> };
    };
    expect(page.task.products[0]).toMatchObject({ product_category_id: 'real-category', product_id: null });
    expect(wrapper.text()).toContain('定制面板');
    expect(wrapper.text()).toContain('自由文本红');
    const images = wrapper.findAllComponents(ProductImage);
    expect(images).toHaveLength(2);
    expect(images[0].props('src')).toContain('/production-tasks/manual/business-files/uploaded-file/');
    expect(images[0].props('name')).toBe('真实产品.png');
    expect(images[1].props('src')).toContain('/production-tasks/manual/business-files/second-file/');
    wrapper.unmount();
  });

  it('PMC选项加载中用已保存跟单员姓名显示，保持禁用与原ID', async () => {
    vi.mocked(api.fetchProductionTask).mockResolvedValue({
      data: {
        id: 'one',
        task_number: 'HT26201',
        status: 'PENDING_VALIDATION',
        salesperson: { display_name: '业务员' },
        products: [],
        followers: [{ id: 'employee-uuid', display_name: '工厂张三', employee_code: 'E1' }],
        delivery_batches: [],
        current_boms: [],
        audit_timeline: []
      },
      etag: 'v1'
    } as never);
    let resolveOptions!: (value: any) => void;
    vi.mocked(api.fetchProductionTaskOptions).mockImplementationOnce(
      () =>
        new Promise(resolve => {
          resolveOptions = resolve;
        })
    );
    const wrapper = mountFormPage(ProductionTaskDetailView, {
      ElDialog: { template: '<section><slot/></section>' },
      AppWindowDialog: { template: '<section><slot/></section>' },
      ElSelect: { name: 'ElSelect', props: ['disabled', 'modelValue'], template: '<div><slot/></div>' },
      ElOption: { name: 'ElOption', props: ['label', 'value'], template: '<span>{{ label }}</span>' }
    });
    await flushPromises();
    await openPmc(wrapper, 'PMC 确认通过');
    await flushPromises();
    expect(pmcOf(wrapper).optionsLoading).toBe(true);
    const follower = wrapper
      .findAllComponents({ name: 'ElSelect' })
      .find(select => Array.isArray(select.props('modelValue')));
    expect(follower?.props('disabled')).toBe(true);
    expect(follower?.text()).toContain('工厂张三');
    expect(pmcOf(wrapper).form.follower_ids).toEqual(['employee-uuid']);
    resolveOptions({ employees: [{ id: 'employee-uuid', display_name: '最新姓名', employee_code: 'E1' }] });
    await flushPromises();
    expect(follower?.text()).toContain('最新姓名');
    wrapper.unmount();
  });

  it('PMC 确认不能沿用空跟单员，明确选择后才提交完整确认字段', async () => {
    const task = {
      id: 'one',
      task_number: 'HT26199',
      status: 'PENDING_VALIDATION',
      order_date: '2026-10-15',
      delivery_date: '2026-11-15',
      salesperson: { id: 'sales-1', display_name: '销售业务员' },
      followers: [],
      products: [],
      current_boms: [],
      audit_timeline: [],
      includes_tax: false,
      delivery_method: 'SINGLE'
    };
    vi.mocked(api.fetchProductionTask).mockResolvedValue({ data: task, etag: 'v1' } as never);
    vi.mocked(api.fetchProductionTaskOptions).mockResolvedValue({ employees: [] } as never);
    vi.mocked(api.decideProductionTaskByPmc).mockResolvedValue({ data: task, etag: 'v2' } as never);
    const wrapper = mountFormPage(ProductionTaskDetailView);
    await flushPromises();
    await openPmc(wrapper, 'PMC 确认通过');
    await flushPromises();
    const pmc = pmcOf(wrapper);
    Object.assign(pmc.form, { planned_start_date: '2026-10-16', planned_end_date: '2026-11-10' });
    await pmc.decide();
    expect(api.decideProductionTaskByPmc).not.toHaveBeenCalled();
    Object.assign(pmc.form, { follower_ids: ['factory-1'], includes_tax: true, tax_rate: 5 });
    await pmc.decide();
    expect(vi.mocked(api.decideProductionTaskByPmc).mock.calls[0]![1]).not.toHaveProperty('planner_id');
    expect(api.decideProductionTaskByPmc).toHaveBeenCalledWith(
      'one',
      expect.objectContaining({
        follower_ids: ['factory-1'],
        includes_tax: true,
        tax_rate: 5,
        delivery_date: '2026-11-15',
        delivery_method: 'SINGLE'
      }),
      'v1'
    );
    wrapper.unmount();
  });
});
