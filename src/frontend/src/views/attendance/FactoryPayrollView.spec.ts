import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import FactoryPayrollView from './FactoryPayrollView.vue'

const api = vi.hoisted(() => ({ getPayrollMonth: vi.fn(), exportPayrollExcelBlob: vi.fn(), workbenchError: vi.fn() }))
const query = vi.hoisted(() => ({ month: '' }))
vi.mock('@/api/attendance', () => api)
vi.mock('vue-router', () => ({ useRoute: () => ({ query }) }))
vi.mock('@/stores/auth', () => ({ useAuthStore: () => ({ hasPermission: () => true }) }))

async function render() {
  vi.setSystemTime(new Date('2027-01-02T04:00:00Z'))
  api.getPayrollMonth.mockImplementation(async ({ month }) => ({
    month, exists: true, batch: { status: 'DRAFT', pay_date: '2027-01-20' },
    attendance_submission: { submitted: true, submitted_by_name: '测试行政', submitted_at: '2027-01-01T00:00:00Z' },
    department_tree: [{ id: 'prod', unit_code: 'DEPT_PRODUCTION', unit_name: '生产部', parent_id: null }],
    items: ['金工车间', '装配车间'].map((name, i) => ({
      id: String(i), employee_name: '员工' + i, department_name: '生产部', department_ids: ['prod'], workshop_name: name,
      pay_type: i ? 'PIECE' : 'HOURLY', base_salary: 5000, income_tax_amount: 60, post_tax_deduction: 100,
      attendance_deduction_detail: {}, social_security_amount: 0, attendance_days: 10, total_hours: 80,
    })),
  }))
  const page = mount(FactoryPayrollView, { global: { stubs: {
    ElDatePicker: { props: ['modelValue'], template: '<input :value="modelValue">' },
    ElPopover: { template: '<div><slot name="reference" /></div>' },
  } } })
  await flushPromises()
  return page
}

afterEach(() => { query.month = ''; vi.useRealTimers(); vi.clearAllMocks() })

describe('工资管理', () => {
  it('跨年默认上月，保留发薪日、提交状态、独立个税和预支栏目，车间筛选联动实发', async () => {
    const page = await render()
    try {
      expect(api.getPayrollMonth).toHaveBeenCalledWith({ month: '2026-12' })
      expect(page.get<HTMLInputElement>('input[aria-label="实际发薪日"]').element.value).toBe('2027-01-20')
      expect(page.text()).toContain('考勤已提交')
      expect(page.text()).not.toMatch(/社保与个税|扣款与部门规则/)
      const labels = page.findAll('thead th').map(cell => cell.text())
      expect(labels).toEqual(expect.arrayContaining(['个人所得税', '预支', '实发工资']))
      expect(page.get('.txt-warm').text()).toContain('9,680.00')
      await page.get('nav button[title="金工车间"]').trigger('click')
      expect(page.findAll('tbody tr')).toHaveLength(1)
      expect(page.get('.txt-warm').text()).toContain('4,840.00')
    } finally { page.unmount() }
  })

  it('从企微链接打开指定月份', async () => {
    query.month = '2026-10'
    const page = await render()
    try { expect(api.getPayrollMonth).toHaveBeenCalledWith({ month: '2026-10' }) } finally { page.unmount() }
  })
})
