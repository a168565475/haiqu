import { flushPromises, mount } from '@vue/test-utils';
import { ElInputNumber, ElMessageBox } from 'element-plus';
import { afterEach, describe, expect, it, vi } from 'vitest';
import FactoryPayroll from './index.vue';

const api = vi.hoisted(() => ({
  getPayrollMonth: vi.fn(),
  exportPayrollExcelBlob: vi.fn(),
  generatePayrollMonth: vi.fn(),
  updatePayrollItem: vi.fn(),
  updatePayrollBatchStatus: vi.fn(),
  workbenchError: vi.fn()
}));
const query = vi.hoisted(() => ({ month: '' }));
vi.mock('@/api/attendance', () => api);
vi.mock('vue-router', () => ({ useRoute: () => ({ query }) }));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: () => true }) }));

async function render(override: object = {}) {
  vi.setSystemTime(new Date('2027-01-02T04:00:00Z'));
  api.getPayrollMonth.mockImplementation(async ({ month }) => ({
    month,
    exists: true,
    batch: { status: 'DRAFT', pay_date: '2027-01-20' },
    attendance_submission: { submitted: true, submitted_by_name: '测试行政', submitted_at: '2027-01-01T00:00:00Z' },
    department_tree: [{ id: 'prod', unit_code: 'DEPT_PRODUCTION', unit_name: '生产部', parent_id: null }],
    items: ['金工车间', '装配车间'].map((name, i) => ({
      id: String(i),
      employee_name: `员工${i}`,
      department_name: '生产部',
      department_ids: ['prod'],
      workshop_name: name,
      pay_type: i ? 'PIECE' : 'HOURLY',
      base_salary: 5000,
      income_tax_amount: 60,
      post_tax_deduction: 100,
      attendance_deduction_detail: {},
      social_security_amount: 0,
      piece_work_amount: 0,
      bonus_amount: 0,
      overtime_amount: 0,
      full_attendance_bonus: 0,
      attendance_deduction: 0,
      fine_amount: 0,
      remark: '',
      attendance_days: 10,
      total_hours: 80
    })),
    ...override
  }));
  const page = mount(FactoryPayroll, {
    global: {
      stubs: {
        ElDatePicker: {
          name: 'ElDatePicker',
          props: ['modelValue', 'type'],
          emits: ['update:modelValue'],
          template: '<input :value="modelValue">'
        },
        ElPopover: { template: '<div><slot name="reference" /></div>' }
      }
    }
  });
  await flushPromises();
  return page;
}

afterEach(() => {
  query.month = '';
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.resetAllMocks();
});
const button = (page: Awaited<ReturnType<typeof render>>, label: string) =>
  page.findAll('button').find(item => item.text() === label)!;

describe('工资管理', () => {
  it('跨年默认上月，保留发薪日、提交状态、独立个税和预支栏目，车间筛选联动实发', async () => {
    const page = await render();
    try {
      expect(api.getPayrollMonth).toHaveBeenCalledWith({ month: '2026-12' });
      expect(page.get<HTMLInputElement>('input[aria-label="实际发薪日"]').element.value).toBe('2027-01-20');
      expect(page.text()).toContain('考勤已提交');
      expect(page.text()).not.toMatch(/社保与个税|扣款与部门规则/);
      const labels = page.findAll('thead th').map(cell => cell.text());
      expect(labels).toEqual(expect.arrayContaining(['个人所得税', '预支', '实发工资']));
      expect(page.get('[data-figure=net]').text()).toContain('9,680.00');
      await page.get('nav button[title="金工车间"]').trigger('click');
      expect(page.findAll('tbody tr')).toHaveLength(1);
      expect(page.get('[data-figure=net]').text()).toContain('4,840.00');
    } finally {
      page.unmount();
    }
  });

  it('从企微链接打开指定月份', async () => {
    query.month = '2026-10';
    const page = await render();
    try {
      expect(api.getPayrollMonth).toHaveBeenCalledWith({ month: '2026-10' });
    } finally {
      page.unmount();
    }
  });

  it('工资草稿修改实际发薪日后须按新日期重算才能锁定，锁定后仅可选工资月份', async () => {
    query.month = '2026-12';
    const month = '2026-12';
    const draft = {
      month,
      exists: true,
      batch: { status: 'DRAFT', pay_date: '2027-01-25' },
      departments: [],
      items: []
    };
    const pay_date = '2027-01-10';
    const picker = (page: Awaited<ReturnType<typeof render>>) =>
      page.findAllComponents({ name: 'ElDatePicker' }).find(item => item.props('type') === 'date')!;
    const page = await render(draft);
    try {
      expect(picker(page).props('modelValue')).toBe('2027-01-25');
      expect(button(page, '核对锁定').element).toHaveProperty('disabled', false);
      picker(page).vm.$emit('update:modelValue', pay_date);
      await flushPromises();
      expect(button(page, '核对锁定').element).toHaveProperty('disabled', true);
      expect(api.generatePayrollMonth).not.toHaveBeenCalled();
      api.generatePayrollMonth.mockResolvedValueOnce({ month, created: 0, updated: 0 });
      api.getPayrollMonth.mockResolvedValueOnce({ ...draft, batch: { status: 'DRAFT', pay_date } });
      await button(page, '刷新考勤并重算').trigger('click');
      await flushPromises();
      expect(api.generatePayrollMonth).toHaveBeenCalledExactlyOnceWith({ month, pay_date });
      expect(button(page, '核对锁定').element).toHaveProperty('disabled', false);
    } finally {
      page.unmount();
    }

    const locked = await render({ ...draft, batch: { status: 'CONFIRMED', pay_date } });
    try {
      expect(locked.text()).toContain('已核对锁定');
      expect(locked.findAllComponents({ name: 'ElDatePicker' }).map(item => item.props('type'))).toEqual(['month']);
    } finally {
      locked.unmount();
    }
  });

  it('改金额整行提交，只有手改个税时才带税额，重算恢复自动', async () => {
    const page = await render();
    try {
      api.updatePayrollItem.mockImplementation(async (_, payload) => ({
        ...payload,
        manual_income_tax: 'income_tax_amount' in payload
      }));
      const change = async (label: string, value: number) => {
        page
          .findAllComponents(ElInputNumber)
          .find(item => item.props('ariaLabel') === label)!
          .vm.$emit('change', value);
        await flushPromises();
      };
      await change('员工0奖金', -20);
      expect(api.updatePayrollItem.mock.calls[0]?.[0]).toBe('0');
      expect(api.updatePayrollItem.mock.calls[0]?.[1]).toMatchObject({
        base_salary: 5000,
        bonus_amount: -20,
        post_tax_deduction: 100
      });
      expect(api.updatePayrollItem.mock.calls[0]?.[1]).not.toHaveProperty('income_tax_amount');
      expect(page.get('[data-figure=net]').text()).toContain('9,660.00');
      await change('员工0个人所得税', 80);
      expect(api.updatePayrollItem.mock.calls[1]?.[1]).toMatchObject({ income_tax_amount: 80 });
      await button(page, '重算').trigger('click');
      await flushPromises();
      expect(api.updatePayrollItem.mock.calls[2]?.[1]).toMatchObject({ reset_income_tax: true });
    } finally {
      page.unmount();
    }
  });

  it('上一格还在保存时再改另一格，排到后面保存，新填的数不会被旧结果盖掉；锁定等全部存完', async () => {
    const page = await render();
    try {
      const replies: Array<() => void> = [];
      api.updatePayrollItem.mockImplementation(
        (_, payload) =>
          new Promise(resolve => {
            replies.push(() => resolve({ ...payload }));
          })
      );
      const cell = (label: string) =>
        page.findAllComponents(ElInputNumber).find(item => item.props('ariaLabel') === label)!;
      cell('员工0个人所得税').vm.$emit('change', 80);
      cell('员工0奖金').vm.$emit('change', 200);
      cell('员工0罚款').vm.$emit('change', 30);
      await flushPromises();
      expect(api.updatePayrollItem).toHaveBeenCalledTimes(1);

      vi.spyOn(ElMessageBox, 'confirm').mockResolvedValueOnce('confirm' as never);
      await button(page, '核对锁定').trigger('click');
      await flushPromises();
      expect(api.updatePayrollBatchStatus).not.toHaveBeenCalled();

      replies[0]!();
      await flushPromises();
      expect(api.updatePayrollItem).toHaveBeenCalledTimes(2);
      expect(api.updatePayrollItem.mock.calls[1]?.[1]).toMatchObject({ bonus_amount: 200, fine_amount: 30 });
      expect(cell('员工0奖金').props('modelValue')).toBe(200);
      expect(api.updatePayrollBatchStatus).not.toHaveBeenCalled();

      replies[1]!();
      await flushPromises();
      expect(api.updatePayrollBatchStatus).toHaveBeenCalledTimes(1);
    } finally {
      page.unmount();
    }
  });

  it('个税没存上而后面还有改动时，下一次保存把个税一起带上', async () => {
    const page = await render();
    try {
      let fail: (reason: unknown) => void = () => {};
      api.updatePayrollItem
        .mockImplementationOnce(
          () =>
            new Promise((_, reject) => {
              fail = reject;
            })
        )
        .mockImplementation(async (_, payload) => ({ ...payload }));
      const cell = (label: string) =>
        page.findAllComponents(ElInputNumber).find(item => item.props('ariaLabel') === label)!;
      cell('员工0个人所得税').vm.$emit('change', 80);
      cell('员工0奖金').vm.$emit('change', 200);
      fail(new Error('网络断开'));
      await flushPromises();
      expect(api.updatePayrollItem.mock.calls[1]?.[1]).toMatchObject({ income_tax_amount: 80, bonus_amount: 200 });
    } finally {
      page.unmount();
    }
  });

  it('备注点进去没改就离开，不提交', async () => {
    const page = await render();
    try {
      api.updatePayrollItem.mockImplementation(async (_, payload) => ({ ...payload }));
      const remark = page.get('input[aria-label="员工0备注"]');
      await remark.trigger('blur');
      expect(api.updatePayrollItem).not.toHaveBeenCalled();
      await remark.setValue('补发');
      await remark.trigger('blur');
      await flushPromises();
      expect(api.updatePayrollItem.mock.calls[0]?.[1]).toMatchObject({ remark: '补发' });
    } finally {
      page.unmount();
    }
  });

  it('锁定前先确认，取消不提交，锁定后金额不可改', async () => {
    const page = await render();
    try {
      const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
      await button(page, '核对锁定').trigger('click');
      await flushPromises();
      expect(confirm.mock.calls[0]?.[0]).toBe('确认将 2026-12 工资表「核对确认并锁定」吗？');
      expect(api.updatePayrollBatchStatus).not.toHaveBeenCalled();
      confirm.mockResolvedValueOnce('confirm' as never);
      const current = await api.getPayrollMonth.mock.results[0]!.value;
      api.getPayrollMonth.mockResolvedValueOnce({ ...current, batch: { ...current.batch, status: 'CONFIRMED' } });
      await button(page, '核对锁定').trigger('click');
      await flushPromises();
      expect(api.updatePayrollBatchStatus).toHaveBeenCalledExactlyOnceWith({ month: '2026-12', status: 'CONFIRMED' });
      expect(page.findAllComponents(ElInputNumber).every(item => item.props('disabled'))).toBe(true);
      expect(button(page, '标记已发放')).toBeDefined();
      expect(button(page, '刷新考勤并重算')).toBeUndefined();
    } finally {
      page.unmount();
    }
  });
});
