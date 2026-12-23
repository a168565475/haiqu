import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import ElementPlus, { ElDatePicker, ElPagination } from 'element-plus';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { WorkshopDailyTable } from '@/types/workshopDailyReport';
import WorkshopDailyReport from './index.vue';

enableAutoUnmount(afterEach);

const fetchReport = vi.hoisted(() => vi.fn());
const auth = vi.hoisted(() => ({
  user: { is_superuser: false },
  permissions: [] as string[],
  hasPermission: (permission: string) => auth.permissions.includes(permission)
}));
vi.mock('@/api/workshopDailyReport', () => ({ fetchWorkshopDailyReport: fetchReport }));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));

const reports = 'workshop_reporting.view_workreport';
const schedules = 'production_scheduling.view_productionschedule';
const metalRow = {
  id: 'row-1',
  task_number: 'HT-001',
  product_name: '折叠椅',
  color: '',
  part_name: '前脚管',
  specification: '19*0.8*440',
  order_quantity: '12000',
  today: '300.5',
  cumulative: '1300',
  remaining: null,
  unit: '支'
};
const response = (data: unknown[], total = data.length) => ({
  data,
  meta: { page: 1, page_size: 20, total, total_pages: Math.max(1, Math.ceil(total / 20)) }
});

async function open() {
  const wrapper = mount(WorkshopDailyReport, { global: { plugins: [ElementPlus] } });
  await flushPromises();
  return wrapper;
}
type Page = Awaited<ReturnType<typeof open>>;
const tab = (wrapper: Page, name: string) => wrapper.findAll('[role="tab"]').find(item => item.text() === name)!;
const requested = () => fetchReport.mock.calls.map(([params]) => params.report as WorkshopDailyTable);
const headers = (wrapper: Page, report: WorkshopDailyTable) =>
  wrapper.findAll(`[data-report="${report}"] thead th`).map(cell => cell.text());
const cells = (wrapper: Page) => wrapper.findAll('tbody td').map(cell => cell.text());

beforeEach(() => {
  vi.useRealTimers();
  fetchReport.mockReset().mockResolvedValue(response([]));
  auth.user = { is_superuser: false };
  auth.permissions = [reports, schedules];
});

it('金工按支显示数量，产品名称和颜色分列，空值显示“—”', async () => {
  fetchReport.mockResolvedValue(response([metalRow]));
  const wrapper = await open();
  expect(fetchReport).toHaveBeenCalledWith(
    { report: 'metal', date: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/), task_number: '', page: 1 },
    expect.any(AbortSignal)
  );
  expect(headers(wrapper, 'metal').slice(0, 3)).toEqual(['生产任务单号', '产品名称', '颜色']);
  expect(wrapper.text()).toContain('单位：支');
  expect(cells(wrapper)).toEqual(['HT-001', '折叠椅', '—', '前脚管', '19*0.8*440', '12,000', '300.5', '1,300', '—']);
});

it('没有排产查看权限时金工停用，直接看缝纫的两张表', async () => {
  auth.permissions = [reports];
  const wrapper = await open();
  expect(tab(wrapper, '金工日报').attributes('disabled')).toBeDefined();
  expect(tab(wrapper, '缝纫日报').attributes('aria-selected')).toBe('true');
  expect(requested()).toEqual(['sewing-detail', 'sewing-orders']);
  expect(headers(wrapper, 'sewing-orders')).toEqual(['生产任务单号', '产品名称', '颜色', '订单量']);
  expect(wrapper.text()).toContain('统计方式待核对');
});

it('方向键只在可看的页签间循环', async () => {
  auth.permissions = [reports];
  const wrapper = await open();
  const list = wrapper.get('[role="tablist"]');
  await list.trigger('keydown', { key: 'ArrowRight' });
  expect(tab(wrapper, '装配日报').attributes('aria-selected')).toBe('true');
  await list.trigger('keydown', { key: 'ArrowRight' });
  expect(tab(wrapper, '缝纫日报').attributes('aria-selected')).toBe('true');
  await list.trigger('keydown', { key: 'End' });
  expect(tab(wrapper, '装配日报').attributes('aria-selected')).toBe('true');
});

it('装配数量带单位，看不到入库量时写明没有权限', async () => {
  fetchReport.mockResolvedValue(
    response([
      {
        id: 'row-1',
        task_number: 'HT-001',
        product_name: '折叠椅',
        color: '红',
        order_quantity: '1200',
        order_unit: '张'
      }
    ])
  );
  const wrapper = await open();
  await tab(wrapper, '装配日报').trigger('click');
  await flushPromises();
  expect(cells(wrapper)).toEqual(['HT-001', '折叠椅', '红', '1,200 张', '无查看权限', '无查看权限', '无查看权限']);
  expect(wrapper.text()).toContain('按车间提交成品入库申请的日期统计。');
});

it('单号停顿后才查询，切换页签时立即带上', async () => {
  const wrapper = await open();
  vi.useFakeTimers();
  fetchReport.mockClear();
  await wrapper.get('input[aria-label="生产任务单号"]').setValue(' HT-2 ');
  expect(fetchReport).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(220);
  expect(fetchReport).toHaveBeenLastCalledWith(
    expect.objectContaining({ report: 'metal', task_number: 'HT-2', page: 1 }),
    expect.any(AbortSignal)
  );
  await wrapper.get('input[aria-label="生产任务单号"]').setValue('HT-3');
  await tab(wrapper, '装配日报').trigger('click');
  await vi.advanceTimersByTimeAsync(0);
  expect(fetchReport).toHaveBeenLastCalledWith(
    expect.objectContaining({ report: 'assembly', task_number: 'HT-3' }),
    expect.any(AbortSignal)
  );
});

it('改日期时中止旧请求，旧结果不再显示', async () => {
  let finish!: (value: unknown) => void;
  fetchReport.mockImplementationOnce(
    () =>
      new Promise(resolve => {
        finish = resolve;
      })
  );
  const wrapper = await open();
  const [, signal] = fetchReport.mock.calls[0];
  wrapper.getComponent(ElDatePicker).vm.$emit('update:modelValue', '2026-11-30');
  await flushPromises();
  expect(signal.aborted).toBe(true);
  finish(response([metalRow]));
  await flushPromises();
  expect(wrapper.text()).not.toContain('HT-001');
  expect(fetchReport).toHaveBeenLastCalledWith(
    expect.objectContaining({ date: '2026-11-30' }),
    expect.any(AbortSignal)
  );
});

it('翻页读取对应页，失败后显示原因并可重试', async () => {
  fetchReport.mockResolvedValue(response([metalRow], 45));
  const wrapper = await open();
  fetchReport.mockRejectedValueOnce({
    isAxiosError: true,
    response: { status: 403, data: { error: { message: '当前岗位没有这张日报的查看权限。' } } }
  });
  wrapper.getComponent(ElPagination).vm.$emit('update:current-page', 2);
  await flushPromises();
  expect(fetchReport).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2 }), expect.any(AbortSignal));
  expect(wrapper.get('[role="alert"]').text()).toContain('当前岗位没有这张日报的查看权限。');
  await wrapper.get('[role="alert"] button').trigger('click');
  await flushPromises();
  expect(fetchReport).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1 }), expect.any(AbortSignal));
  expect(wrapper.text()).toContain('HT-001');
});
