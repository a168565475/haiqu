import { expect, it } from 'vitest'
import type { NotificationTarget } from '@/types/notifications'
import { notificationRoute } from './notificationTarget'

const event = 'ATTENDANCE_MONTH_SUBMITTED'
const target = {
  target_key: 'factory-payroll',
  route_name: 'factory-payroll',
  object_id: '12345678-1234-4321-8123-123456789012',
  params: { month: '2026-09' },
}

it('考勤月表通知打开提交月份的工资管理页', () => {
  expect(notificationRoute(event, target)).toEqual({
    name: 'factory-payroll', params: {}, query: { month: '2026-09' },
  })
})

it('考勤月表通知拒绝错误月份、额外参数和其他页面', () => {
  const invalidTargets: NotificationTarget[] = [
    { ...target, params: { month: '2026-13' } },
    { ...target, params: { ...target.params, other: '1' } },
    { ...target, query: { month: '2026-08' } },
    { ...target, target_key: 'other' },
    { ...target, route_name: 'payroll-profiles' },
  ]
  for (const invalid of invalidTargets) {
    expect(() => notificationRoute(event, invalid)).toThrow()
  }
})
