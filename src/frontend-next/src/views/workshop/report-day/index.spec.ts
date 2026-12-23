import { flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElPagination } from 'element-plus';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import WorkReportDeleteDialog from '@/components/workshop/WorkReportDeleteDialog.vue';
import WorkReportDay from './index.vue';

const api = vi.hoisted(() => ({ detail: vi.fn() }));
const router = vi.hoisted(() => ({ push: vi.fn() }));
const auth = vi.hoisted(() => ({ user: { is_superuser: true }, hasPermission: vi.fn(() => false) }));

vi.mock('vue-router', () => ({
  useRoute: () => ({
    params: { productionDate: '2026-09-28' },
    query: { schedule_product_id: 'schedule-product-1' }
  }),
  useRouter: () => router
}));
vi.mock('@/api/workshopReporting', () => ({
  fetchWorkReportDay: api.detail,
  deleteWorkReport: vi.fn(),
  fetchWorkReport: vi.fn()
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));

const report = {
  id: 'report-1',
  report_number: 'BG-001',
  production_task: { task_number: 'HT-001' },
  product: { name: '折叠椅', number: 'CHAIR-01' },
  workshop: { name: '装配' },
  recorder: '录入人',
  updated_by: '修改人',
  total_amount: '12.5000',
  can_delete: false,
  lines: [
    {
      id: 'line-1',
      employee_name: '员工甲',
      production_line: 2,
      craft_name: '装配',
      operation_name: '上螺丝',
      display_name: '椅架',
      quantity: '5.0000',
      unit_price: '2.5000',
      amount: '12.50'
    }
  ]
};
const response = (data: unknown[], total = data.length) => ({
  data,
  meta: { page: 1, page_size: 20, total, total_pages: 1 }
});

async function open() {
  const wrapper = mount(WorkReportDay, { global: { plugins: [ElementPlus] } });
  await flushPromises();
  return wrapper;
}
const button = (wrapper: Awaited<ReturnType<typeof open>>, label: string) =>
  wrapper.findAll('button').find(item => item.text() === label);

beforeEach(() => {
  vi.clearAllMocks();
  auth.user = { is_superuser: true };
  api.detail.mockResolvedValue(response([]));
});

describe('内部作业计划报工日期明细', () => {
  it('用生产任务单号作为记录标题，报工单号紧跟其后，产品名称和编号分开显示', async () => {
    api.detail.mockResolvedValue(response([report]));
    const wrapper = await open();

    const card = wrapper.get('section[aria-label="HT-001"]');
    expect(card.get('h2').text()).toBe('HT-001');
    expect(card.get('h2 + span').text()).toBe('BG-001');
    expect(card.findAll('dl > div').map(item => item.text())).toEqual([
      '产品名称折叠椅',
      '产品编号CHAIR-01',
      '车间装配',
      '录入人录入人',
      '最后修改修改人'
    ]);
    expect(card.text()).toContain('¥12.5');
    expect(card.findAll('tbody td').map(cell => cell.text())).toEqual([
      '员工甲',
      '2线',
      '装配',
      '上螺丝',
      '椅架',
      '5',
      '2.5',
      '12.5'
    ]);
    wrapper.unmount();
  });

  it('查询和返回汇总都保留排产产品筛选', async () => {
    const wrapper = await open();

    expect(api.detail).toHaveBeenCalledWith(
      '2026-09-28',
      expect.objectContaining({ schedule_product_id: 'schedule-product-1' })
    );
    expect(wrapper.text()).toContain('已按当前作业计划筛选');

    await button(wrapper, '返回汇总')!.trigger('click');
    expect(router.push).toHaveBeenCalledWith({
      name: 'work-report-days',
      query: { schedule_product_id: 'schedule-product-1' }
    });
    wrapper.unmount();
  });

  it('编辑看修改权限，删除只看接口给的 can_delete', async () => {
    api.detail.mockResolvedValue(response([report]));
    const manager = await open();
    expect(button(manager, '删除')).toBeUndefined();
    await button(manager, '编辑')!.trigger('click');
    expect(router.push).toHaveBeenCalledWith({ name: 'work-report-edit', params: { reportId: 'report-1' } });
    manager.unmount();

    auth.user = { is_superuser: false };
    api.detail.mockResolvedValue(response([{ ...report, can_delete: true }]));
    const reader = await open();
    expect(button(reader, '编辑')).toBeUndefined();
    await button(reader, '删除')!.trigger('click');
    expect(reader.getComponent(WorkReportDeleteDialog).props()).toMatchObject({
      modelValue: true,
      report: { id: 'report-1' }
    });
    reader.unmount();
  });

  it('删掉当前页最后一条后退到上一页', async () => {
    api.detail.mockResolvedValue(response([{ ...report, can_delete: true }], 21));
    const wrapper = await open();
    wrapper.getComponent(ElPagination).vm.$emit('update:current-page', 2);
    await flushPromises();
    expect(api.detail).toHaveBeenLastCalledWith('2026-09-28', expect.objectContaining({ page: 2 }));
    wrapper.getComponent(WorkReportDeleteDialog).vm.$emit('deleted');
    await flushPromises();
    expect(api.detail).toHaveBeenLastCalledWith('2026-09-28', expect.objectContaining({ page: 1 }));
    wrapper.unmount();
  });

  it('加载失败时显示后端原因，可重新加载', async () => {
    api.detail.mockRejectedValueOnce({
      isAxiosError: true,
      response: { status: 400, data: { error: { message: '日期无效' } } }
    });
    const wrapper = await open();
    expect(wrapper.get('[role="alert"]').text()).toContain('日期无效');
    await button(wrapper, '重新加载')!.trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('当日暂无报工明细');
    wrapper.unmount();
  });
});
