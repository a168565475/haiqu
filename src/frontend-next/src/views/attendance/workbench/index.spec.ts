import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { WorkbenchMatrixData } from '@/types/attendance';
import AttendanceWorkbench from './index.vue';

const api = vi.hoisted(() => ({
  getAttendanceMatrix: vi.fn(),
  exportAttendanceMatrixBlob: vi.fn(),
  quickSyncAttendance: vi.fn(),
  workbenchError: () => '月表读取失败'
}));
vi.mock('@/api/attendance', () => api);
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }));
// 两种身份都拥有考勤查看、同步权限，只有超级管理员能看工资和推送设置。
const auth = vi.hoisted(() => ({
  user: { is_superuser: false },
  hasPermission: (key: string): boolean =>
    auth.user.is_superuser ||
    ['attendance.view_attendance', 'attendance.sync_attendance', 'attendance.view_payroll'].includes(key)
}));
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }));

const matrix: WorkbenchMatrixData = {
  month: '2026-09',
  days_in_month: 30,
  work_dates: ['2026-09-01'],
  rest_dates: [],
  has_data: true,
  last_synced_at: null,
  available_months: ['2026-09'],
  departments: ['生产部'],
  department_tree: [
    { id: 'company', unit_code: 'HAIQU', unit_name: '嗨趣', parent_id: null },
    { id: 'production', unit_code: 'DEPT_PRODUCTION', unit_name: '生产部', parent_id: 'company' },
    { id: 'finance', unit_code: 'DEPT_FINANCE', unit_name: '财务部', parent_id: 'company' }
  ],
  directory_summaries: {},
  can_sync_employees: false,
  summary: { employee_count: 1, total_attendance_days: 1, total_hours: 8, abnormal_employees: 0 },
  employees: [
    {
      user_id: 'demo',
      name: '测试员工甲',
      department_name: '生产部',
      employee_id: 'employee-a',
      employee_code: null,
      department_ids: ['production'],
      workshop_name: '金工车间',
      attendance_days: 1,
      total_hours: 8,
      late_count: 0,
      early_count: 0,
      missing_count: 0,
      abnormal_days: 0,
      cells: {
        '2026-09-01': {
          date: '2026-09-01',
          in_time: '08:00',
          out_time: '16:00',
          in_warn: false,
          out_warn: false,
          label: '',
          hours: 8,
          is_abnormal: false,
          is_empty: false,
          has_override: false,
          override_status: '',
          missing_punch: false,
          absent_flag: false,
          leave_kind: '',
          override: null,
          raw_punches: [],
          daily_summary: null
        }
      }
    }
  ]
};

const adminMatrix: WorkbenchMatrixData = {
  ...matrix,
  can_sync_employees: true,
  summary: { ...matrix.summary, total_salary: 3000 },
  config: {
    default_base_salary: 3000,
    default_full_attendance_bonus: 0,
    auto_sync_employees: false,
    nightly_push_enabled: false,
    nightly_push_user_ids: []
  },
  employees: matrix.employees.map(employee => ({
    ...employee,
    salary: {
      base_salary: 3000,
      required_days: 20,
      daily_rate: 150,
      absent_days: 0,
      half_deduct_days: 0,
      deduct_days: 0,
      deduct_amount: 0,
      full_attendance_bonus_config: 0,
      full_attendance_bonus: 0,
      bonus: 0,
      final_salary: 3000
    }
  }))
};

let wrapper: ReturnType<typeof mount>;
const button = (label: string) => wrapper.findAll('button').find(b => b.text() === label)!;
const choice = (label: string) =>
  wrapper
    .findAll('label')
    .find(l => l.text() === label)!
    .get('input');

async function render(superuser = false) {
  vi.setSystemTime(new Date('2026-09-02T04:00:00Z'));
  auth.user.is_superuser = superuser;
  api.getAttendanceMatrix.mockResolvedValue(superuser ? adminMatrix : matrix);
  wrapper = mount(AttendanceWorkbench, {
    global: {
      stubs: {
        AppWindowDialog: true,
        ElSelect: true,
        ElPopover: { template: '<div><slot name="reference" /></div>' },
        ElDatePicker: {
          props: ['modelValue'],
          emits: ['update:modelValue'],
          template: `<input type="month" :value="modelValue" @input="$emit('update:modelValue', $event.target.value)">`
        }
      }
    }
  });
  await flushPromises();
}
afterEach(() => {
  wrapper.unmount();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe('考勤月表', () => {
  it('全部部门和车间筛选都将纯计件排在最后，组内仍按部门、车间和姓名排序', async () => {
    const row = (name: string, pay_type: 'HOURLY' | 'PIECE', workshop_name = '金工车间') => ({
      ...matrix.employees[0]!,
      name,
      user_id: name,
      employee_id: name,
      pay_type,
      workshop_name
    });
    api.getAttendanceMatrix.mockResolvedValueOnce({
      ...matrix,
      employees: [
        row('员工01', 'PIECE'),
        row('员工05', 'HOURLY'),
        row('员工02', 'HOURLY', '装配车间'),
        row('员工04', 'PIECE'),
        row('员工03', 'HOURLY'),
        { ...row('员工06', 'HOURLY', ''), department_name: '财务部', department_ids: ['finance'] }
      ]
    });
    await render();
    const names = () => wrapper.findAll('tbody .col-name').map(cell => cell.attributes('title'));
    expect(names()).toEqual(['员工06', '员工03', '员工05', '员工02', '员工01', '员工04']);
    await wrapper.get('nav button[title="金工车间"]').trigger('click');
    expect(names()).toEqual(['员工03', '员工05', '员工01', '员工04']);
  });

  it('合计里显示企业微信的加班小时，不再显示总工时；没有加班就不写', async () => {
    await render();
    expect(wrapper.get('.col-total:not(th)').text()).not.toMatch(/加班|8h/);
    wrapper.unmount();
    const [first] = matrix.employees;
    const cell = { ...first!.cells['2026-09-01']!, overtime_hours: 1.5 };
    const worked = { ...first!, overtime_hours: 1.5, daily_fine_total: 20, cells: { '2026-09-01': cell } };
    api.getAttendanceMatrix.mockResolvedValueOnce({ ...matrix, employees: [worked] });
    await render();
    expect(wrapper.get('td.col-total').text()).toContain('加班 1.5h');
    expect(wrapper.get('td.col-total').text()).toContain('罚¥20');
    expect(wrapper.get('td.col-day').attributes('title')).toContain('加班 1.5小时');
  });

  it('左侧只显示有人的部门和车间，月表、明细、汇总和导出均跟随选择', async () => {
    const first = adminMatrix.employees[0]!;
    const other = {
      ...first,
      user_id: 'demo-2',
      employee_id: 'employee-b',
      name: '测试员工乙',
      workshop_name: '装配车间'
    };
    const total = {
      employee_count: 2,
      total_attendance_days: 2,
      total_hours: 16,
      abnormal_employees: 0,
      total_salary: 6000
    };
    api.getAttendanceMatrix.mockResolvedValueOnce({
      ...adminMatrix,
      employees: [first, other],
      summary: total,
      directory_summaries: {
        production: total,
        'workshop:金工车间': adminMatrix.summary,
        'workshop:装配车间': adminMatrix.summary
      }
    });
    await render(true);
    const tree = wrapper.get('nav[aria-label="部门架构"]');
    expect(tree.text()).not.toMatch(/财务部|嗨趣（直属）|未分配/);
    expect(tree.findAll('button').map(b => b.attributes('aria-label'))).toEqual([
      '全部部门，2 人',
      '生产部，2 人',
      '金工车间，1 人',
      '装配车间，1 人'
    ]);
    await tree.get('[title="金工车间"]').trigger('click');
    expect(wrapper.get('tbody').text()).not.toContain('生产部');
    expect(wrapper.get('tbody').text()).toContain('测试员工甲');
    expect(wrapper.get('tbody').text()).not.toContain('测试员工乙');
    expect(wrapper.get('.month-stats').text()).toContain('3,000.00');
    await choice('明细列表').setValue(true);
    expect(wrapper.get('thead').text()).not.toContain('部门');
    expect(wrapper.get('tbody').text()).not.toContain('生产部');
    await tree.get('[title="装配车间"]').trigger('click');
    expect(wrapper.get('tbody').text()).toContain('测试员工乙');
    expect(wrapper.get('tbody').text()).not.toContain('测试员工甲');
    vi.stubGlobal(
      'URL',
      class extends URL {
        static createObjectURL = () => 'blob:demo';
        static revokeObjectURL = vi.fn();
      }
    );
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    api.exportAttendanceMatrixBlob.mockResolvedValue(new Blob());
    await button('导出 Excel').trigger('click');
    expect(api.exportAttendanceMatrixBlob).toHaveBeenCalledWith({
      month: '2026-09',
      factory_only: false,
      directory: 'workshop:装配车间'
    });
    await tree.get('[title="生产部"]').trigger('click');
    expect(wrapper.findAll('tbody tr')).toHaveLength(2);
    expect(wrapper.get('.month-stats').text()).toContain('6,000.00');
    expect(api.getAttendanceMatrix).toHaveBeenCalledOnce();
  });

  it('普通考勤同步员可以查打卡，月表不展示工资、扣款和推送配置', async () => {
    await render();
    expect(wrapper.get('tbody').text()).toContain('08:00');
    expect(wrapper.text()).not.toMatch(/工资|底薪|奖金|计薪|推送|扣款/);
  });

  it('即便有工资查看权限，普通用户月表也没有工资列，当月不可提交，已结束月份可提交或撤回', async () => {
    await render();
    expect(wrapper.get('thead').text()).not.toContain('工资');
    expect(button('提交考勤给财务')).toBeUndefined();
    api.getAttendanceMatrix.mockResolvedValueOnce({ ...matrix, month: '2026-08' });
    await wrapper.get('input[type="month"]').setValue('2026-08');
    await flushPromises();
    expect(button('提交考勤给财务')).toBeDefined();
    api.getAttendanceMatrix.mockResolvedValueOnce({
      ...matrix,
      month: '2026-07',
      submission: {
        submitted: true,
        submitted_by_name: '行政',
        submitted_at: '2026-08-01T01:00:00Z',
        remark: ''
      }
    });
    await wrapper.get('input[type="month"]').setValue('2026-07');
    await flushPromises();
    expect(button('撤回重核')).toBeDefined();
    expect(button('提交考勤给财务')).toBeUndefined();
    expect(wrapper.text()).toContain('已提交财务');
  });

  it('超级管理员能看到工资列、汇总和计薪推送设置', async () => {
    await render(true);
    expect(wrapper.get('thead').text()).toContain('工资');
    expect(wrapper.get('tbody').text()).toContain('3,000.00');
    expect(wrapper.get('.month-stats').text()).toContain('3,000.00');
    expect(wrapper.text()).toContain('同步与推送设置');
  });

  it('日历右上角按实际登记显示扣、支、补、图标识和金额提示', async () => {
    const row = adminMatrix.employees[0]!;
    const cell = {
      ...row.cells['2026-09-01']!,
      has_override: true,
      advance_amount: 100,
      fine_amount: 30,
      attachment_count: 1,
      override: { punch_in: '08:00', advance_amount: 100, fine_amount: 30 }
    };
    api.getAttendanceMatrix.mockResolvedValueOnce({
      ...adminMatrix,
      employees: [{ ...row, cells: { '2026-09-01': cell } }]
    });
    await render(true);
    const day = wrapper.get('tbody td[title*="当日预支"]');
    expect(day.attributes('title')).toContain('当日预支 ¥100');
    expect(day.text()).toContain('08:00');
    for (const mark of ['支', '扣', '补', '图']) expect(day.text()).toContain(mark);
  });

  it('勾选含无打卡后，导出与表格使用同一筛选条件', async () => {
    await render();
    vi.stubGlobal(
      'URL',
      class extends URL {
        static createObjectURL = () => 'blob:demo';
        static revokeObjectURL = vi.fn();
      }
    );
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
    api.exportAttendanceMatrixBlob.mockResolvedValue(new Blob());
    await choice('含无打卡').setValue(true);
    await flushPromises();
    const filters = api.getAttendanceMatrix.mock.calls.at(-1)?.[0];
    expect(filters).toMatchObject({ month: '2026-09', include_empty: true });
    await button('导出 Excel').trigger('click');
    await flushPromises();
    expect(api.exportAttendanceMatrixBlob.mock.calls[0]?.[0]).toEqual(filters);
  });

  it('月表和明细显示同一份打卡数据', async () => {
    await render();
    expect(wrapper.get('table').text()).toContain('出勤汇总');
    await choice('明细列表').setValue(true);
    expect(wrapper.get('tbody').text()).toContain('2026-09-01');
    expect(wrapper.get('tbody').text()).toContain('08:00');
    await choice('月表视图').setValue(true);
    expect(wrapper.get('table').text()).toContain('出勤汇总');
    expect(api.quickSyncAttendance).not.toHaveBeenCalled();
  });

  it('姓名无匹配时提示调整筛选，不引导重新同步', async () => {
    await render();
    api.getAttendanceMatrix.mockResolvedValueOnce({
      ...matrix,
      employees: [],
      summary: {
        employee_count: 0,
        total_attendance_days: 0,
        total_hours: 0,
        abnormal_employees: 0
      }
    });
    await wrapper.get('input[placeholder*="姓名"]').setValue('未匹配姓名');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(api.getAttendanceMatrix.mock.calls.at(-1)?.[0]).toMatchObject({ search: '未匹配姓名' });
    const result = wrapper.get('.month-body').text();
    expect(result).toContain('没有符合条件');
    expect(result).not.toContain('一键同步');
  });

  it('已选车间搜不到时隐藏空分组，不显示别的车间，也不误导出其他人', async () => {
    await render();
    await wrapper.get('nav button[title="金工车间"]').trigger('click');
    api.getAttendanceMatrix.mockResolvedValueOnce({
      ...matrix,
      employees: [{ ...matrix.employees[0]!, name: '其他员工', workshop_name: '装配车间' }],
      directory_summaries: { 'workshop:装配车间': matrix.summary }
    });
    const input = wrapper.get('input[placeholder*="姓名"]');
    await input.setValue('其他员工');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(wrapper.find('nav button[title="金工车间"]').exists()).toBe(false);
    expect(wrapper.get('.month-body').text()).toContain('金工车间没有符合条件的考勤记录');
    expect(button('导出 Excel').attributes('disabled')).toBeDefined();
    await input.setValue('');
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(wrapper.get('nav button[title="金工车间"]').attributes('aria-pressed')).toBe('true');
    expect(wrapper.get('tbody').text()).toContain('测试员工甲');
  });

  it('切换月份读取失败后不再显示前一个月的员工数据', async () => {
    await render();
    expect(wrapper.get('tbody').text()).toContain('测试员工甲');
    api.getAttendanceMatrix.mockRejectedValueOnce(new Error('network'));
    await wrapper.get('input[type="month"]').setValue('2026-08');
    await flushPromises();
    expect(api.getAttendanceMatrix.mock.calls.at(-1)?.[0]).toMatchObject({ month: '2026-08' });
    expect(wrapper.text()).toContain('月表读取失败');
    expect(wrapper.text()).not.toContain('测试员工甲');
  });
});
