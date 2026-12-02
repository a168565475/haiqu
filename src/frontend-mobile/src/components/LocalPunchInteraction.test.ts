import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, expect, it, vi } from 'vitest'
import type { PunchAssignment } from '@/api/attendancePunch'
import PunchPage from '@/pages/attendance/punch.vue'

const realPunch = vi.hoisted(() => ({
  getPunchStatus: vi.fn(), getPunchAssignments: vi.fn(), submitPunch: vi.fn(),
}))
const wecom = vi.hoisted(() => ({
  isWeComBrowser: () => false, startWeComLogin: vi.fn(), getCurrentPunchLocation: vi.fn(),
}))
vi.mock('@/api/attendancePunch', () => realPunch)
vi.mock('@/utils/wecom', () => wecom)
vi.mock('@/utils/wecomLocation', () => wecom)

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
})

const assignment: PunchAssignment = {
  assignment_id: 'preview-task', task_number: 'HT-A', product_name: '折叠椅 · 60×117 · 红色',
  product_base_name: '折叠椅', product_color: '红色', operation_name: '装配',
  display_name: '装配', unit: '次', required_quantity: '20.0000', completed_quantity: '13.0000', production_line: 1,
}

it('在普通浏览器按所选员工的派工提交，成功后可查看今日记录并再填一笔', async () => {
  const loadAssignments = vi.fn().mockResolvedValue([assignment])
  const submitReports = vi.fn().mockResolvedValue(undefined)
  const page = mount(PunchPage, { props: { preview: { employeeName: '体验员工甲', loadAssignments, submitReports } } })
  try {
    await flushPromises()
    expect(page.get('.punch-page').attributes('data-shift')).toBe('evening')
    expect(page.text()).toContain('体验员工甲')
    const button = page.get('.punch-button')
    expect(button.text()).toContain('体验下班打卡')
    expect(button.attributes('disabled')).toBeUndefined()
    await button.trigger('click')
    await flushPromises()
    const dialog = page.get('dialog')
    expect(dialog.element.open).toBe(true)
    expect(dialog.findAll('.assignment-summary > *').map(cell => cell.text())).toEqual(['HT-A', '折叠椅', '装配'])
    expect(dialog.text()).not.toMatch(/60×117|红色|本次填写/)
    expect(dialog.findAll('.assignment-details > *').map(cell => cell.text())).toEqual([
      expect.stringMatching(/总次数\s*20/), expect.stringMatching(/已完成\s*13/), '',
    ])
    expect(dialog.get('[type="submit"]').text()).toContain('确认体验报工')
    const input = dialog.get('input')
    expect(input.attributes('placeholder')).toBe('报工数量')
    await input.setValue('8')
    await dialog.get('form').trigger('submit')
    await flushPromises()
    expect(dialog.element.open).toBe(true)
    expect(input.element.value).toBe('8')
    expect(dialog.text()).toMatch(/(剩余|可报|最多|超过)[^。]*7/)
    expect(submitReports).not.toHaveBeenCalled()
    await input.setValue('7')
    submitReports.mockRejectedValueOnce(new Error('报工保存失败'))
    await dialog.get('form').trigger('submit')
    await flushPromises()
    expect(dialog.element.open).toBe(true)
    expect(input.element.value).toBe('7')
    expect(dialog.get('[role="alert"]').text()).toContain('报工保存失败')
    expect(page.text()).not.toContain('体验报工已提交')
    await dialog.get('form').trigger('submit')
    await flushPromises()
    expect(submitReports).toHaveBeenLastCalledWith([{ assignment_id: assignment.assignment_id, quantity: 7 }])
    expect(dialog.element.open).toBe(false)
    expect(page.text()).toContain('体验报工已提交')
    expect(page.get('a[href="/m/production-report?view=today"]').text()).toBe('查看今日报工记录')
    const retry = page.findAll('button').find(el => el.text().includes('再填一笔'))
    expect(retry).toBeDefined()
    await retry!.trigger('click')
    expect(page.text()).not.toContain('体验报工已提交')
    loadAssignments.mockResolvedValue([{ ...assignment, task_number: 'HT-B' }])
    await page.get('.punch-button').trigger('click')
    await flushPromises()
    expect(dialog.text()).toContain('HT-B')
    expect(dialog.get('input').element.value).toBe('')
    expect(loadAssignments).toHaveBeenCalledTimes(2)
    for (const action of [...Object.values(realPunch), wecom.getCurrentPunchLocation, wecom.startWeComLogin]) {
      expect(action).not.toHaveBeenCalled()
    }
  } finally {
    page.unmount()
  }
})

it('多项派工点确认时聚焦第一处漏填、格式错误或超量的输入框，全部有效时提交', async () => {
  const loadAssignments = async () => [assignment, { ...assignment, assignment_id: '2:3', operation_name: '包装' }]
  const submitReports = vi.fn().mockResolvedValue(undefined)
  const page = mount(PunchPage, { attachTo: document.body, props: { preview: { employeeName: '体验员工甲', loadAssignments, submitReports } } })
  try {
    await flushPromises()
    await page.get('.punch-button').trigger('click')
    await flushPromises()
    const dialog = page.get('dialog')
    const [first, second] = dialog.findAll('input')
    const confirm = dialog.get<HTMLButtonElement>('button[type="submit"]').element
    const clickConfirm = async () => {
      confirm.focus()
      confirm.click()
      await flushPromises()
    }
    await clickConfirm()
    expect(document.activeElement).toBe(first.element)
    await first.setValue('0')
    for (const value of ['', '1.5', '8']) {
      await second.setValue(value)
      await clickConfirm()
      expect(dialog.element.open).toBe(true)
      expect(document.activeElement).toBe(second.element)
    }
    await second.setValue('7')
    await clickConfirm()
    expect(submitReports).toHaveBeenCalledExactlyOnceWith([{ assignment_id: assignment.assignment_id, quantity: 0 }, { assignment_id: '2:3', quantity: 7 }])
    expect(dialog.element.open).toBe(false)
    expect(page.text()).toContain('体验报工已提交')
  } finally {
    page.unmount()
  }
})

it('提交中防止重复发送，派工版本过期后重新读取再报', async () => {
  const loadAssignments = vi.fn().mockResolvedValue([assignment])
  let rejectFirst!: (error: Error) => void
  const submitReports = vi.fn().mockImplementationOnce(() => new Promise<void>((_, reject) => { rejectFirst = reject }))
    .mockResolvedValue(undefined)
  const page = mount(PunchPage, { props: { preview: { employeeName: '体验员工甲', loadAssignments, submitReports } } })
  try {
    await flushPromises()
    await page.get('.punch-button').trigger('click')
    await flushPromises()
    const dialog = page.get('dialog')
    const form = dialog.get('form')
    const confirm = form.get<HTMLButtonElement>('[type="submit"]')
    await dialog.get('input').setValue('1')
    await form.trigger('submit')
    expect(confirm.element.disabled).toBe(true)
    await form.trigger('submit')
    expect(submitReports).toHaveBeenCalledTimes(1)
    rejectFirst(Object.assign(new Error(), { isAxiosError: true, response: { status: 412, data: { detail: '派工已更新' } } }))
    await flushPromises()
    expect(confirm.element.disabled).toBe(true)
    expect(dialog.get('input').element.value).toBe('1')
    loadAssignments.mockResolvedValueOnce([])
    await dialog.get('[role="alert"] button').trigger('click')
    await flushPromises()
    expect(form.text()).toContain('暂无派工任务')
    await form.trigger('submit')
    await flushPromises()
    expect(submitReports).toHaveBeenLastCalledWith([])
    expect(page.text()).toContain('体验打卡已完成')
    expect(page.text()).not.toContain('体验报工已提交')
  } finally {
    page.unmount()
  }
})
