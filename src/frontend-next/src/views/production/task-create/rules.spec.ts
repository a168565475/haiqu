import { flushPromises } from '@vue/test-utils';
import { ElMessage } from 'element-plus';
import { AxiosError } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as api from '@/api/productionTasks';
import { mountFormPage } from '@/test/form-page';
import ProductionTaskCreateView from '@/views/production/task-create/index.vue';

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock('vue-router', () => ({
  useRoute: () => ({ params: {}, query: {}, name: 'production-task-create' }),
  useRouter: () => router
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: () => true, moduleCan: () => true }) }));
vi.mock('@/components/InquiryWangEditor.vue', () => ({ default: { template: '<div />' } }));
vi.mock('@/api/productionTasks', async original => ({
  ...(await original<typeof import('@/api/productionTasks')>()),
  fetchProductionTaskOptions: vi.fn(),
  reserveProductionTaskContractNumber: vi.fn(),
  fetchProductionSalesOrderSources: vi.fn(),
  fetchProductionSalesOrderSource: vi.fn(),
  createProductionTask: vi.fn(),
  createProductionOrderFromSalesOrder: vi.fn()
}));

describe('生产建单与独立跟单员', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.fetchProductionTaskOptions).mockResolvedValue({
      employees: [],
      products: [],
      colors: [],
      currencies: [],
      units: [],
      detail_template: [],
      recent_task_numbers: ['HT26198']
    } as never);
    vi.mocked(api.reserveProductionTaskContractNumber).mockResolvedValue({
      contract_number: 'HT-2026-001',
      token: 'reservation'
    });
    vi.mocked(api.fetchProductionSalesOrderSources).mockResolvedValue({ data: [] } as never);
    vi.mocked(api.fetchProductionSalesOrderSources).mockResolvedValue({ data: [] } as never);
    vi.spyOn(ElMessage, 'warning').mockImplementation(() => ({ close: vi.fn() }));
  });

  it('没有销售订单时仍展示手动创建入口', async () => {
    const wrapper = mountFormPage(ProductionTaskCreateView);
    await flushPromises();
    const manual = wrapper.findAll('button').find(button => button.text().includes('手动创建'));
    expect(manual).toBeDefined();
    await manual!.trigger('click');
    expect(router.push).toHaveBeenCalledWith({ name: 'production-task-manual-create', query: {} });
    wrapper.unmount();
  });

  it('通过生产专用来源接口读取销售订单', async () => {
    vi.mocked(api.fetchProductionSalesOrderSources).mockResolvedValue({ data: [] } as never);
    const wrapper = mountFormPage(ProductionTaskCreateView);
    await flushPromises();
    expect(api.fetchProductionSalesOrderSources).toHaveBeenCalledWith(undefined);
    wrapper.unmount();
  });

  it('仅显示尚未按原数量分配完成的销售订单', async () => {
    vi.mocked(api.fetchProductionSalesOrderSources).mockResolvedValue({
      data: [
        { id: 'full', has_remaining_production_capacity: false },
        { id: 'remaining', has_remaining_production_capacity: true }
      ]
    } as never);
    vi.mocked(api.fetchProductionSalesOrderSource).mockResolvedValue({
      data: { id: 'remaining', status: 'CONFIRMED', delivery_batches: [], lines: [] }
    } as never);
    const wrapper = mountFormPage(ProductionTaskCreateView);
    await flushPromises();
    const page = wrapper.vm as unknown as { orderChoices: Array<{ id: string }> };
    expect(page.orderChoices.map(item => item.id)).toEqual(['remaining']);
    wrapper.unmount();
  });

  it.each(['成功', '等待超时', '校验未通过'])('销售来源建单保留人工 HT 编号及提交结果：%s', async outcome => {
    const showError = vi.spyOn(ElMessage, 'error').mockImplementation(() => ({ close: vi.fn() }));
    vi.mocked(api.createProductionOrderFromSalesOrder).mockResolvedValue({
      data: { id: 'new-task', task_number: 'HT26200' },
      etag: 'v1'
    } as never);
    if (outcome === '等待超时')
      vi.mocked(api.createProductionOrderFromSalesOrder).mockRejectedValueOnce(
        new AxiosError('timeout', 'ECONNABORTED')
      );
    if (outcome === '校验未通过')
      vi.mocked(api.createProductionOrderFromSalesOrder).mockRejectedValueOnce(
        new AxiosError('400', 'ERR_BAD_REQUEST', undefined, undefined, {
          status: 400,
          data: { error: { field_errors: { quantity: ['数量超过剩余额度'] } } }
        } as never)
      );
    const wrapper = mountFormPage(ProductionTaskCreateView);
    await flushPromises();
    const page = wrapper.vm as unknown as {
      taskNumberSuffix: string;
      selectedBatchId: string;
      order: unknown;
      colorLines: unknown[];
      plan: Record<string, unknown>;
      save: (submit: boolean) => Promise<void>;
    };
    page.taskNumberSuffix = '26200';
    page.order = {
      id: 'sales-1',
      currency_code: 'CNY',
      total_amount_cny: '100',
      salesperson: { id: 'salesperson' },
      merchandiser: { id: 'sales-follower' },
      delivery_batches: [
        {
          id: 'batch-1',
          status: 'ACTIVE',
          planned_delivery_date: '2026-11-15',
          lines: [{ id: 'batch-line-1', sales_order_line_id: 'line-1', quantity: '100', remaining_quantity: '100' }]
        }
      ],
      lines: [
        { id: 'line-1', unit_price_cny: '1.0000', quality_requirements: '质量要求', packaging_requirements: '包装要求' }
      ]
    };
    page.selectedBatchId = 'batch-1';
    page.colorLines = [
      {
        key: 'draft-1',
        sourceLineId: 'batch-line-1',
        productColorId: 'color-1',
        quantity: 100,
        specialRequirements: '',
        packagingMethod: ''
      }
    ];
    Object.assign(page.plan, {
      followerIds: ['factory-follower'],
      orderDate: '2026-10-15',
      deliveryDate: '2026-11-15',
      salespersonId: 'salesperson'
    });
    await page.save(false);
    expect(api.createProductionOrderFromSalesOrder).toHaveBeenCalledTimes(1);
    if (outcome !== '成功') {
      expect(showError).toHaveBeenCalledWith(
        outcome === '等待超时' ? expect.stringContaining('生产任务列表按 HT26200 查看状态') : '数量超过剩余额度'
      );
      expect(router.replace).not.toHaveBeenCalled();
      expect(page.taskNumberSuffix).toBe('26200');
      expect(page.colorLines).toHaveLength(1);
    }
    expect(api.createProductionOrderFromSalesOrder).toHaveBeenCalledWith(
      expect.objectContaining({ task_number: 'HT26200', delivery_batch_id: 'batch-1' })
    );
    const payload = vi.mocked(api.createProductionOrderFromSalesOrder).mock.calls[0]![0];
    expect(payload).toHaveProperty('follower_ids', ['factory-follower']);
    expect(payload).not.toHaveProperty('factory_merchandiser_id');
    expect(payload).not.toHaveProperty('planner_id');
    wrapper.unmount();
  });
});
