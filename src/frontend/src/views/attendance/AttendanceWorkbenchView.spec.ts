import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { WorkbenchMatrixData } from '@/types/attendance'
import AttendanceWorkbenchView from './AttendanceWorkbenchView.vue'

const api = vi.hoisted(() => ({
  getAttendanceMatrix: vi.fn(), exportAttendanceMatrixBlob: vi.fn(), quickSyncAttendance: vi.fn(),
  workbenchError: () => '月表读取失败',
}))
vi.mock('@/api/attendance', () => api)
// 两种身份都拥有考勤查看、同步权限，只有超级管理员能看工资和推送设置。
const auth = vi.hoisted(() => ({
  user: { is_superuser: false },
  hasPermission: (key: string): boolean => auth.user.is_superuser || ['attendance.view_attendance', 'attendance.sync_attendance'].includes(key),
}))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => auth }))

const matrix: WorkbenchMatrixData = {
  month: '2026-09', days_in_month: 30, work_dates: ['2026-09-01'], rest_dates: [],
  has_data: true, last_synced_at: null, available_months: ['2026-09'], departments: ['生产部'],
  can_sync_employees: false,
  summary: { employee_count: 1, total_attendance_days: 1, total_hours: 8, abnormal_employees: 0 },
  employees: [{
    user_id: 'demo', name: '测试员工甲', department_name: '生产部', employee_id: null, employee_code: null,
    attendance_days: 1, total_hours: 8, late_count: 0, early_count: 0, missing_count: 0, abnormal_days: 0,
    cells: { '2026-09-01': {
      date: '2026-09-01', in_time: '08:00', out_time: '16:00', in_warn: false, out_warn: false,
      label: '', hours: 8, is_abnormal: false, is_empty: false, has_override: false, override_status: '',
      missing_punch: false, absent_flag: false, leave_kind: '', override: null, raw_punches: [], daily_summary: null,
    } },
  }],
}

const adminMatrix: WorkbenchMatrixData = {
  ...matrix, can_sync_employees: true,
  summary: { ...matrix.summary, total_salary: 3000 },
  config: { default_base_salary: 3000, default_full_attendance_bonus: 0, auto_sync_employees: false,
    nightly_push_enabled: false, nightly_push_user_ids: [] },
  employees: matrix.employees.map(employee => ({
    ...employee,
    salary: { base_salary: 3000, required_days: 20, daily_rate: 150, absent_days: 0, half_deduct_days: 0,
      deduct_days: 0, deduct_amount: 0, full_attendance_bonus_config: 0, full_attendance_bonus: 0, bonus: 0, final_salary: 3000 },
  })),
}

let wrapper: ReturnType<typeof mount>
const button = (label: string) => wrapper.findAll('button').find(b => b.text() === label)!
const choice = (label: string) => wrapper.findAll('label').find(l => l.text() === label)!.get('input')

async function render(superuser = false) {
  vi.setSystemTime(new Date('2026-09-02T04:00:00Z'))
  auth.user.is_superuser = superuser
  api.getAttendanceMatrix.mockResolvedValue(superuser ? adminMatrix : matrix)
  wrapper = mount(AttendanceWorkbenchView, { global: { stubs: {
    AppWindowDialog: true, AttendanceScheduleDialog: true, ElSelect: true,
    ElPopover: { template: '<div><slot name="reference" /></div>' },
    ElDatePicker: { props: ['modelValue'], emits: ['update:modelValue'],
      template: `<input type="month" :value="modelValue" @input="$emit('update:modelValue', $event.target.value)">` },
  } } })
  await flushPromises()
}
afterEach(() => {
  wrapper.unmount()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
  vi.clearAllMocks()
})

describe('考勤月表', () => {
  it('普通考勤同步员可以查打卡，月表不展示工资、扣款和推送配置', async () => {
    await render()
    expect(wrapper.get('tbody').text()).toContain('08:00')
    expect(wrapper.text()).not.toMatch(/工资|底薪|奖金|计薪|推送|扣款/)
  })

  it('超级管理员能看到工资列、汇总和计薪推送设置', async () => {
    await render(true)
    expect(wrapper.get('thead').text()).toContain('工资')
    expect(wrapper.get('tbody').text()).toContain('3,000.00')
    expect(wrapper.get('.erp-list-filter').text()).toContain('3,000.00')
    expect(wrapper.text()).toContain('计薪与推送')
  })

  it('勾选含无打卡后，导出与表格使用同一筛选条件', async () => {
    await render()
    vi.stubGlobal('URL', class extends URL { static createObjectURL = () => 'blob:demo'; static revokeObjectURL = vi.fn() })
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
    api.exportAttendanceMatrixBlob.mockResolvedValue(new Blob())
    await choice('含无打卡').setValue(true)
    await flushPromises()
    const filters = api.getAttendanceMatrix.mock.calls.at(-1)?.[0]
    expect(filters).toMatchObject({ month: '2026-09', include_empty: true })
    await button('导出 Excel').trigger('click')
    await flushPromises()
    expect(api.exportAttendanceMatrixBlob.mock.calls[0]?.[0]).toEqual(filters)
  })

  it('月表和明细显示同一份打卡数据', async () => {
    await render()
    expect(wrapper.get('table').text()).toContain('出勤汇总')
    await choice('明细列表').setValue(true)
    expect(wrapper.get('tbody').text()).toContain('2026-09-01')
    expect(wrapper.get('tbody').text()).toContain('08:00')
    await choice('月表视图').setValue(true)
    expect(wrapper.get('table').text()).toContain('出勤汇总')
    expect(api.quickSyncAttendance).not.toHaveBeenCalled()
  })

  it('姓名无匹配时提示调整筛选，不引导重新同步', async () => {
    await render()
    api.getAttendanceMatrix.mockResolvedValueOnce({ ...matrix, employees: [], summary: {
      employee_count: 0, total_attendance_days: 0, total_hours: 0, abnormal_employees: 0,
    } })
    await wrapper.get('input[placeholder*="姓名"]').setValue('未匹配姓名')
    await button('查询').trigger('click')
    await flushPromises()
    expect(api.getAttendanceMatrix.mock.calls.at(-1)?.[0]).toMatchObject({ search: '未匹配姓名' })
    const result = wrapper.get('.erp-list-data').text()
    expect(result).toContain('没有符合条件')
    expect(result).not.toContain('一键同步')
  })

  it('切换月份读取失败后不再显示前一个月的员工数据', async () => {
    await render()
    expect(wrapper.get('tbody').text()).toContain('测试员工甲')
    api.getAttendanceMatrix.mockRejectedValueOnce(new Error('network'))
    await wrapper.get('input[type="month"]').setValue('2026-08')
    await flushPromises()
    expect(api.getAttendanceMatrix.mock.calls.at(-1)?.[0]).toMatchObject({ month: '2026-08' })
    expect(wrapper.text()).toContain('月表读取失败')
    expect(wrapper.text()).not.toContain('测试员工甲')
  })
})
