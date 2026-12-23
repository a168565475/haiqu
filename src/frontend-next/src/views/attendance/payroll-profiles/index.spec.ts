import { flushPromises, mount } from '@vue/test-utils';
import { createMemoryHistory, createRouter } from 'vue-router';
import { createPinia, setActivePinia } from 'pinia';
import { ElInputNumber, ElMessageBox } from 'element-plus';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useAuthStore } from '@/stores/auth';
import PayrollProfiles from './index.vue';

const payroll = vi.hoisted(() => ({
  getEmployeePayrollProfiles: vi.fn(),
  bulkSaveEmployeePayrollProfiles: vi.fn(),
  updateEmployeeEmploymentStatus: vi.fn(),
  workbenchError: () => '保存失败，请重试'
}));
vi.mock('@/api/attendance', () => payroll);
const departments = [
  { id: 'company', unit_code: 'HAIQU', unit_name: '嗨趣', parent_id: null },
  { id: 'production', unit_code: 'DEPT_PRODUCTION', unit_name: '生产部', parent_id: 'company' },
  { id: 'quality', unit_code: 'QUALITY', unit_name: '品质部', parent_id: 'company' }
];
const departmentButton = (wrapper: ReturnType<typeof mount>, title: string) =>
  wrapper.get(`nav[aria-label="部门架构"] button[title="${title}"]`);
const button = (wrapper: ReturnType<typeof mount>, label: string) =>
  wrapper.findAll('button').find(item => item.text() === label)!;
const wrappers: ReturnType<typeof mount>[] = [];
let pinia: ReturnType<typeof createPinia>;
const employee = (index: number, fields: object) => ({
  id: `employee-${index}`,
  employee_code: `EMP-${index}`,
  department: '生产部',
  display_name: '',
  workshop_name: '',
  department_ids: [] as string[],
  ...fields
});

async function render() {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/payroll/profiles', component: PayrollProfiles }]
  });
  await router.push('/payroll/profiles');
  const wrapper = mount(
    { template: '<router-view />' },
    {
      global: {
        plugins: [pinia, router],
        stubs: {
          SocialSecurityDialog: true,
          AttendanceDeductionRuleDialog: true,
          AppWindowDialog: {
            props: ['modelValue', 'title'],
            template:
              '<section v-if="modelValue" role="dialog"><h2>{{ title }}</h2><slot /><slot name="footer" /></section>'
          }
        }
      }
    }
  );
  wrappers.push(wrapper);
  await flushPromises();
  return wrapper;
}

async function renderPayrollProfiles() {
  const wrapper = await render();
  expect(wrapper.get('h1').text()).toBe('薪资档案');
  return wrapper;
}

beforeEach(() => {
  vi.resetAllMocks();
  pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().applyAuthResponse({
    authenticated: true,
    user: {
      id: 1,
      username: 'manager',
      display_name: '管理员',
      is_superuser: false,
      employee: { id: 'admin', employee_code: 'ADMIN', display_name: '管理员', status: 'ACTIVE' },
      permissions: [],
      data_scope: 'ALL'
    }
  });
});
afterEach(() => {
  wrappers.splice(0).forEach(wrapper => wrapper.unmount());
  vi.restoreAllMocks();
});

describe('薪资档案', () => {
  it('按生产部实际车间分组，兼岗不重复，查询和清空保留所选车间', async () => {
    const tree = [
      ...departments,
      { id: 'warehouse', unit_code: 'DEPT_WAREHOUSE', unit_name: '仓储部', parent_id: 'company', status: 'ACTIVE' }
    ];
    const employees = [
      employee(1, {
        display_name: '人员甲',
        department: '仓储部、生产部',
        department_ids: ['warehouse', 'production'],
        workshop_name: '金工车间',
        wecom_departments: [{ id: 5, name: '装配车间' }]
      }),
      employee(2, { display_name: '人员乙', department_ids: ['production'], workshop_name: '装配车间' }),
      employee(3, { display_name: '人员丙', department_ids: ['production'], workshop_name: '' }),
      employee(4, {
        display_name: '人员丁',
        department: '仓储部',
        department_ids: ['warehouse'],
        workshop_name: '金工车间'
      })
    ];
    useAuthStore().user!.permissions = ['attendance.view_payroll', 'attendance.manage_payroll'];
    payroll.getEmployeePayrollProfiles.mockResolvedValue({
      rows: employees.map(e => ({
        employee_id: e.id,
        display_name: e.display_name,
        employee_code: e.employee_code,
        department_name: e.department,
        department_ids: e.department_ids,
        workshop_name: e.workshop_name,
        in_factory: true,
        pay_type: 'HOURLY',
        base_salary: 2000,
        full_attendance_bonus: null,
        social_security_personal: 123.45,
        payroll_remark: ''
      })),
      department_tree: tree,
      departments: [],
      counts: { factory: 4, non_factory: 0, all: 4, left: 0 },
      default_full_attendance_bonus: 80
    });
    const wrapper = await renderPayrollProfiles();
    const select = (name: string) => departmentButton(wrapper, name).trigger('click');
    const names = () => wrapper.findAll('tbody td[title^="人员"]').map(cell => cell.text());
    expect(departmentButton(wrapper, '全部部门').attributes('aria-label')).toBe('全部部门，4 人');
    expect(wrapper.get('thead').text()).not.toContain('部门');
    expect(wrapper.findAll('thead th')).toHaveLength(wrapper.findAll('colgroup col').length);
    expect(wrapper.get('tbody tr').findAll('td')).toHaveLength(wrapper.findAll('thead th').length);
    expect(wrapper.get('nav[aria-label="部门架构"]').text()).not.toMatch(/品质部|嗨趣（直属）|未分配部门/);
    await select('生产部');
    expect(names()).toEqual(['人员甲', '人员乙', '人员丙']);
    for (const name of ['金工车间', '装配车间', '未分配车间']) {
      expect(departmentButton(wrapper, name).attributes('aria-label')).toBe(`${name}，1 人`);
    }
    await select('金工车间');
    expect(names()).toEqual(['人员甲']);
    const remark = '[aria-label="人员甲发薪备注"]';
    await wrapper.get(remark).setValue('保留金工备注');
    const search = wrapper.get('[aria-label="搜索薪资档案"]');
    await search.setValue('人员乙');
    await wrapper.get('form').trigger('submit');
    expect(names()).toEqual([]);
    expect(wrapper.find('nav button[title="金工车间"]').exists()).toBe(false);
    expect(
      wrapper
        .get('nav[aria-label="部门架构"]')
        .findAll('button')
        .map(item => item.attributes('aria-label'))
    ).toEqual(['全部部门，1 人', '生产部，1 人', '装配车间，1 人']);
    expect(wrapper.get('td.empty').text()).toContain('金工车间');
    await search.setValue('');
    await search.trigger('keydown', { key: 'Enter' });
    expect(names()).toEqual(['人员甲']);
    expect(departmentButton(wrapper, '金工车间').attributes('aria-pressed')).toBe('true');
    await select('装配车间');
    expect(names()).toEqual(['人员乙']);
    await select('未分配车间');
    expect(names()).toEqual(['人员丙']);
    await select('仓储部');
    expect(names()).toEqual(['人员丁', '人员甲']);
    await select('金工车间');
    expect(wrapper.get(remark).element).toHaveProperty('value', '保留金工备注');
    expect(payroll.getEmployeePayrollProfiles).toHaveBeenCalledExactlyOnceWith({ scope: 'factory' });
    expect(payroll.bulkSaveEmployeePayrollProfiles).not.toHaveBeenCalled();
  });
  it('没有工资查看权限时不能从独立网址读取薪资档案', async () => {
    useAuthStore().user!.permissions = ['attendance.view_attendance'];
    const wrapper = await render();
    expect(wrapper.text()).toContain('无权查看薪资档案');
    expect(payroll.getEmployeePayrollProfiles).not.toHaveBeenCalled();
  });
  it('薪资档案用 ID 匹配部门，切部门保留未保存的修改', async () => {
    useAuthStore().user!.permissions = ['attendance.view_payroll', 'attendance.manage_payroll'];
    const profile = {
      department_name: '同名部门',
      in_factory: true,
      pay_type: 'HOURLY',
      base_salary: 2000,
      full_attendance_bonus: null,
      social_security_personal: 123.45,
      payroll_remark: ''
    };
    payroll.getEmployeePayrollProfiles.mockResolvedValue({
      rows: [
        { ...profile, employee_id: 'employee-1', display_name: '人员甲', department_ids: ['production'] },
        { ...profile, employee_id: 'employee-2', display_name: '人员乙', department_ids: ['quality'] }
      ],
      department_tree: departments,
      departments: [],
      counts: { factory: 2, non_factory: 0, all: 2, left: 0 },
      default_full_attendance_bonus: 80
    });
    const wrapper = await renderPayrollProfiles();
    await departmentButton(wrapper, '生产部').trigger('click');
    expect(departmentButton(wrapper, '生产部').attributes('aria-pressed')).toBe('true');
    expect(wrapper.get('tbody').text()).toContain('人员甲');
    expect(wrapper.get('tbody').text()).not.toContain('人员乙');
    await wrapper.get('[aria-label="人员甲发薪备注"]').setValue('保留输入');
    await departmentButton(wrapper, '品质部').trigger('click');
    expect(wrapper.get('tbody').text()).toContain('人员乙');
    expect(wrapper.get('tbody').text()).not.toContain('人员甲');
    await departmentButton(wrapper, '全部部门').trigger('click');
    expect(wrapper.get('[aria-label="人员甲发薪备注"]').element).toHaveProperty('value', '保留输入');
    expect(wrapper.text()).toContain('保存全部修改 (1)');
    expect(payroll.getEmployeePayrollProfiles).toHaveBeenCalledExactlyOnceWith({ scope: 'factory' });
    const amount = wrapper.findAllComponents(ElInputNumber).find(c => c.props('ariaLabel') === '人员乙个人社保（元）')!;
    expect(amount.props('valueOnClear')).toBe(123.45);
    amount.vm.$emit('update:modelValue', 0);
    amount.vm.$emit('change', 0);
    await flushPromises();
    payroll.bulkSaveEmployeePayrollProfiles.mockResolvedValueOnce({ saved: 2 });
    await button(wrapper, '保存全部修改 (2)').trigger('click');
    await flushPromises();
    const saved = payroll.bulkSaveEmployeePayrollProfiles.mock.calls[0]![0];
    expect(saved[0]).toMatchObject({ employee_id: 'employee-1', payroll_remark: '保留输入' });
    expect(saved[0]).not.toHaveProperty('social_security_personal');
    expect(saved[1]).toMatchObject({ employee_id: 'employee-2', social_security_personal: 0 });
  });
  it('薪资按姓名、编码和部门本地查询，清空或滚动后保留草稿且不重复读取', async () => {
    useAuthStore().user!.permissions = ['attendance.view_payroll', 'attendance.manage_payroll'];
    const rows = Array.from({ length: 60 }, (_, i) => ({
      employee_id: `employee-${i}`,
      display_name: `人员${i}`,
      employee_code: `CODE-${i}`,
      department_ids: [i === 59 ? 'quality' : 'production'],
      department_name: i === 59 ? '品质部' : '生产部',
      in_factory: true,
      pay_type: 'HOURLY',
      base_salary: 2000,
      full_attendance_bonus: null,
      social_security_personal: 123.45,
      payroll_remark: ''
    }));
    payroll.getEmployeePayrollProfiles.mockResolvedValue({
      rows,
      department_tree: departments,
      departments: [],
      counts: { factory: 60, non_factory: 0, all: 60, left: 0 },
      default_full_attendance_bonus: 80
    });
    const wrapper = await renderPayrollProfiles();
    const search = wrapper.get('[aria-label="搜索薪资档案"]');
    const scroll = wrapper.get('.sheet-frame');
    const remark = '[aria-label="人员0发薪备注"]';
    await wrapper.get(remark).setValue('不丢失');
    // 品质部排在生产部之前，最后一行是生产部的人员58。
    expect(wrapper.find('[aria-label="人员59发薪备注"]').exists()).toBe(true);
    expect(wrapper.find('[aria-label="人员58发薪备注"]').exists()).toBe(false);
    scroll.element.scrollTop = 57 * 44;
    await scroll.trigger('scroll');
    expect(wrapper.find(remark).exists()).toBe(false);
    expect(wrapper.find('[aria-label="人员59发薪备注"]').exists()).toBe(false);
    expect(wrapper.find('[aria-label="人员58发薪备注"]').exists()).toBe(true);
    await search.setValue(' code-59 ');
    await search.trigger('keydown', { key: 'Enter' });
    expect(scroll.element.scrollTop).toBe(0);
    expect(wrapper.findAll('tbody tr')).toHaveLength(1);
    expect(wrapper.get('tbody').text()).toContain('人员59');
    expect(departmentButton(wrapper, '品质部').attributes('aria-label')).toBe('品质部，1 人');
    expect(wrapper.find('nav button[title="生产部"]').exists()).toBe(false);
    await search.setValue('');
    await search.trigger('keydown', { key: 'Enter' });
    await departmentButton(wrapper, '生产部').trigger('click');
    await search.setValue('code-59');
    await search.trigger('keydown', { key: 'Enter' });
    expect(wrapper.get('tbody').text()).toContain('暂无员工记录');
    await search.setValue('人员52');
    await wrapper.get('form').trigger('submit');
    expect(wrapper.get('tbody').text()).toContain('人员52');
    await search.setValue('生产部');
    await wrapper.get('form').trigger('submit');
    expect(wrapper.findAll('tbody tr')).toHaveLength(59);
    await departmentButton(wrapper, '全部部门').trigger('click');
    await search.setValue('');
    await search.trigger('keydown', { key: 'Enter' });
    expect(wrapper.findAll('tbody tr')).toHaveLength(60);
    expect(wrapper.get(remark).element).toHaveProperty('value', '不丢失');
    expect(wrapper.text()).toContain('保存全部修改 (1)');
    expect(payroll.getEmployeePayrollProfiles).toHaveBeenCalledExactlyOnceWith({ scope: 'factory' });
    expect(payroll.bulkSaveEmployeePayrollProfiles).not.toHaveBeenCalled();
  });
  it('仅有薪资查看权限时仍可从标题切到只读档案，切换范围不读取员工目录', async () => {
    useAuthStore().user!.permissions = ['attendance.view_payroll'];
    payroll.getEmployeePayrollProfiles.mockResolvedValue({
      rows: [],
      department_tree: departments,
      departments: [],
      counts: { factory: 0, non_factory: 0, all: 0, left: 0 },
      default_full_attendance_bonus: 80
    });
    const wrapper = await renderPayrollProfiles();
    expect(payroll.getEmployeePayrollProfiles).toHaveBeenCalledExactlyOnceWith({ scope: 'factory' });
    expect(wrapper.text()).toContain('80 元/月');
    expect(wrapper.text()).not.toContain('保存全部修改');
    expect(wrapper.text()).not.toContain('工厂部门白名单');
    expect(wrapper.text()).not.toContain('状态操作');
    await wrapper
      .findAll('label')
      .find(item => item.text().includes('已离职'))!
      .get('input')
      .setValue(true);
    await flushPromises();
    expect(payroll.getEmployeePayrollProfiles).toHaveBeenLastCalledWith({ scope: 'left' });
  });
  it('有未保存的修改时切换范围先确认，取消则留在原处', async () => {
    useAuthStore().user!.permissions = ['attendance.view_payroll', 'attendance.manage_payroll'];
    payroll.getEmployeePayrollProfiles.mockResolvedValue({
      rows: [
        {
          employee_id: 'employee-1',
          display_name: '人员甲',
          employee_code: 'EMP-1',
          department_name: '生产部',
          department_ids: ['production'],
          in_factory: true,
          pay_type: 'HOURLY',
          base_salary: 2000,
          full_attendance_bonus: null,
          social_security_personal: 0,
          payroll_remark: ''
        }
      ],
      department_tree: departments,
      departments: [],
      counts: { factory: 1, non_factory: 0, all: 1, left: 0 },
      default_full_attendance_bonus: 80
    });
    const wrapper = await renderPayrollProfiles();
    const left = () =>
      wrapper
        .findAll('label')
        .find(item => item.text().includes('已离职'))!
        .get('input')
        .setValue(true);
    await wrapper.get('[aria-label="人员甲发薪备注"]').setValue('还没保存');
    const confirm = vi.spyOn(ElMessageBox, 'confirm').mockRejectedValueOnce('cancel');
    await left();
    await flushPromises();
    expect(confirm.mock.calls[0]?.[0]).toContain('1 人的修改还没保存');
    expect(payroll.getEmployeePayrollProfiles).toHaveBeenCalledOnce();
    expect(wrapper.get('[aria-label="人员甲发薪备注"]').element).toHaveProperty('value', '还没保存');
  });

  it('办理离职默认同时禁用企业微信，失败留在窗口里', async () => {
    useAuthStore().user!.permissions = ['attendance.view_payroll', 'attendance.manage_payroll'];
    payroll.getEmployeePayrollProfiles.mockResolvedValue({
      rows: [
        {
          employee_id: 'employee-1',
          display_name: '人员甲',
          employee_code: 'EMP-1',
          department_name: '生产部',
          department_ids: ['production'],
          in_factory: true,
          pay_type: 'HOURLY',
          base_salary: 2000,
          full_attendance_bonus: null,
          social_security_personal: 0,
          payroll_remark: ''
        }
      ],
      department_tree: departments,
      departments: [],
      counts: { factory: 1, non_factory: 0, all: 1, left: 0 },
      default_full_attendance_bonus: 80
    });
    const wrapper = await renderPayrollProfiles();
    await button(wrapper, '办理离职').trigger('click');
    payroll.updateEmployeeEmploymentStatus.mockRejectedValueOnce(new Error('offline'));
    await button(wrapper, '确认离职').trigger('click');
    await flushPromises();
    expect(wrapper.get('[role="dialog"]').text()).toContain('保存失败，请重试');
    payroll.updateEmployeeEmploymentStatus.mockResolvedValueOnce({ wecom_sync: { synced: true, message: '已禁用' } });
    await button(wrapper, '确认离职').trigger('click');
    await flushPromises();
    expect(payroll.updateEmployeeEmploymentStatus).toHaveBeenLastCalledWith('employee-1', {
      action: 'LEAVE',
      left_at: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/),
      sync_to_wecom: true
    });
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    expect(payroll.getEmployeePayrollProfiles).toHaveBeenCalledTimes(2);
  });
});
