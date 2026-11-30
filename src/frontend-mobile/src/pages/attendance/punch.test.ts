import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import PunchPage from './punch.vue'

const mock = vi.hoisted(() => ({ read: vi.fn(), assignments: vi.fn(), submit: vi.fn(), position: vi.fn(), inWeCom: vi.fn(), verify: vi.fn() }))
vi.mock('@/api/attendancePunch', () => ({ getPunchStatus: mock.read, getPunchAssignments: mock.assignments, submitPunch: mock.submit }))
vi.mock('@/utils/wecomLocation', () => ({ getCurrentPunchLocation: mock.position }))
vi.mock('@/utils/wecom', () => ({ isWeComBrowser: mock.inWeCom, startWeComLogin: mock.verify }))
const state = { etag: '"A"', date: '2026-11-28', employee_name: '王明', locations: [{ name: '厂区', detail: '厂区东门' }], records: [], blocked_reason: '' }
const location = { latitude: 29, longitude: 120 }
const task = { assignment_id: 'a', task_number: 'HT26202', product_base_name: '折叠椅', product_name: '折叠椅 · 60×117 · 红色', operation_name: '安装椅背', unit: '次', required_quantity: '200.0000', completed_quantity: '80.0000' }
const receipt = { time: '2026-11-28T09:00:00+08:00', location: '厂区' }
const pages: ReturnType<typeof mount>[] = []
async function open() {
  const view = mount(PunchPage, { attachTo: document.body })
  pages.push(view)
  await flushPromises()
  return view
}
beforeEach(() => {
  sessionStorage.clear()
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  mock.assignments.mockResolvedValue([task, { ...task, assignment_id: 'b', operation_name: '缝靠背', unit: '套' }])
  mock.inWeCom.mockReturnValue(true)
  mock.read.mockResolvedValue(state)
  mock.position.mockResolvedValue(location)
  mock.submit.mockResolvedValue(receipt)
})
afterEach(() => { for (const page of pages.splice(0)) page.unmount() })

describe('手机打卡', () => {
  it('独立页面省去返回入口，阻止整页拖动和缩放，长提示仍能在卡片内滑动', async () => {
    const page = await open()
    expect(page.find('nav, a[href="/m/"]').exists()).toBe(false)
    const card = page.get('.punch-card').element
    function gesture(type: string, y = 0, fingers = 1) {
      const event = Object.assign(new Event(type, { bubbles: true, cancelable: true }), {
        touches: Array.from({ length: fingers }, () => ({ clientY: y })),
      })
      card.dispatchEvent(event)
      return event.defaultPrevented
    }
    gesture('touchstart', 100)
    expect(gesture('touchmove', 70)).toBe(true)
    expect(gesture('gesturestart')).toBe(true)
    expect(gesture('dblclick')).toBe(true)
    expect(gesture('contextmenu')).toBe(true)
    Object.defineProperties(card, { clientHeight: { value: 300 }, scrollHeight: { value: 600 } })
    gesture('touchstart', 100)
    expect(gesture('touchmove', 70)).toBe(false)
    expect(gesture('touchmove', 90)).toBe(true)
    expect(gesture('touchmove', 60, 2)).toBe(true)
  })
  it('点击时才定位，只提交一次，收到企微回执后显示提交成功并读取最新记录', async () => {
    let locate!: (result: typeof location) => void
    mock.position.mockImplementation(() => new Promise(resolve => { locate = resolve }))
    const page = await open()
    expect(page.text()).toContain('厂区东门')
    expect(page.get('.site').text()).toContain('厂区')
    expect(mock.position).not.toHaveBeenCalled()
    const button = page.get('.punch-button')
    await button.trigger('click')
    expect(button.attributes('disabled')).toBeDefined()
    await button.trigger('click')
    expect(mock.position).toHaveBeenCalledTimes(1)
    locate(location)
    await flushPromises()
    expect(mock.submit).toHaveBeenCalledExactlyOnceWith(location, '"A"', 'morning', undefined)
    expect(mock.read).toHaveBeenCalledTimes(2)
    expect(page.text()).toContain('打卡记录已提交至企业微信')
  })
  it('定位失败不能提交，点重试时重新取位置', async () => {
    mock.position.mockRejectedValueOnce(new Error('定位未授权'))
    const page = await open()
    await page.get('.punch-button').trigger('click')
    await flushPromises()
    expect(mock.submit).not.toHaveBeenCalled()
    expect(page.text()).toContain('定位未授权')
    await page.get('.punch-button').trigger('click')
    await flushPromises()
    expect(mock.submit).toHaveBeenCalledOnce()
  })
  it('提交结果不确定时只允许先读回，避免再次发送', async () => {
    mock.submit.mockRejectedValueOnce(new Error('结果未确认'))
    const page = await open()
    await page.get('.punch-button').trigger('click')
    await flushPromises()
    expect(page.text()).not.toContain('已提交至企业微信')
    expect(page.get('.punch-button').text()).toContain('重新核对')
    await page.get('.punch-button').trigger('click')
    await flushPromises()
    expect(mock.read).toHaveBeenCalledTimes(2)
    expect(mock.submit).toHaveBeenCalledTimes(1)
  })
  it('非企业微信或不满足考勤规则时禁用打卡', async () => {
    mock.inWeCom.mockReturnValueOnce(false)
    const browser = await open()
    expect(document.title).toBe('嗨趣 ERP')
    expect(browser.get('.preview-link').text()).toContain('体验效果')
    expect(browser.get('.punch-button strong').text()).toBe('正式打卡')
    expect(browser.text()).toContain('请在手机企业微信中打开')
    expect(mock.read).not.toHaveBeenCalled()
    mock.read.mockResolvedValueOnce({ ...state, blocked_reason: '未设置打卡地点' })
    const blocked = await open()
    expect(blocked.text()).toContain('未设置打卡地点')
    expect(blocked.get('.punch-button').attributes('disabled')).toBeDefined()
  })
  it('缺企微身份时只自动授权一次；返回后仍失败须员工主动重新验证', async () => {
    mock.read.mockRejectedValue({ isAxiosError: true, response: {status: 403, data: { error: {code: 'PUNCH_WECOM_AUTH_REQUIRED', message: '请验证企业微信身份'} } } })
    mock.verify.mockReturnValue(true)
    await open()
    const returned = await open()
    expect(mock.verify).toHaveBeenCalledExactlyOnceWith('/attendance/punch')
    expect(returned.text()).toContain('请验证企业微信身份')
    await returned.get('.punch-button').trigger('click')
    expect(mock.verify).toHaveBeenCalledTimes(2)
    expect(mock.submit).not.toHaveBeenCalled()
  })
  it('体验和取消不定位，每个本人派工都要填，允许 0，分别上传数量和所属时段', async () => {
    const page = await open()
    expect(page.get('.preview-link').attributes('href')).toBe('/static/previews/attendance-bb1e91c3c2bd1f27a7961b9b/index.html')
    await page.get('#tab-evening').trigger('click')
    await page.get('.punch-button').trigger('click')
    await flushPromises()
    expect(page.get('dialog').attributes('open')).toBeDefined()
    const confirm = page.get<HTMLButtonElement>('button[type="submit"]').element
    expect(confirm.disabled).toBe(false)
    confirm.click()
    expect(document.activeElement).toBe(page.get('#punch-a').element)
    expect(page.get('.assignment-summary').findAll(':scope > *').map(cell => cell.text())).toEqual(['HT26202', '折叠椅', '安装椅背'])
    expect(page.get('.assignment-details').text()).toBe('总次数200次已完成80次')
    expect(page.get('#punch-a').attributes('placeholder')).toBe('报工数量')
    expect(page.get('dialog').text()).not.toMatch(/添加任务|移除|体验|60×117|红色/)
    await page.get('#punch-a').setValue('-1')
    expect(page.find('.quantity-hint').exists()).toBe(true)
    await page.get('#punch-a').setValue('1.5')
    confirm.focus()
    confirm.click()
    expect(document.activeElement).toBe(page.get('#punch-a').element)
    await page.get('#punch-a').setValue('121')
    confirm.click()
    await flushPromises()
    expect(page.get('.quantity-hint').text()).toContain('剩余可报 120次')
    await page.get('button[aria-label="取消"]').trigger('click')
    expect(mock.position).not.toHaveBeenCalled()
    await page.get('.punch-button').trigger('click')
    await flushPromises()
    await page.get('#punch-a').setValue('0')
    confirm.click()
    expect(document.activeElement).toBe(page.get('#punch-b').element)
    expect(mock.position).not.toHaveBeenCalled()
    await page.get('#punch-b').setValue('24')
    expect(page.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(mock.submit).toHaveBeenCalledExactlyOnceWith(location, '"A"', 'evening', [{ assignment_id: 'a', quantity: 0 }, { assignment_id: 'b', quantity: 24 }])
    expect(page.get('.receipt').text()).toContain('报工已提交，等待主管核实。')
    expect(page.get('.records').text()).not.toContain('已打卡')
    await page.get('#tab-morning').trigger('click')
    expect(page.text()).not.toContain('打卡记录已提交至企业微信')
    expect(page.find('.receipt').exists()).toBe(false)
    expect(page.get('.punch-button').attributes('disabled')).toBeUndefined()
  })
  it('清单失败与无派工区分，成功读取空清单后可以签退', async () => {
    mock.assignments.mockRejectedValueOnce(new Error('派工读取超时')).mockResolvedValueOnce([])
    const page = await open()
    await page.get('#tab-evening').trigger('click')
    await page.get('.punch-button').trigger('click')
    await flushPromises()
    expect(page.get('dialog').text()).toContain('派工读取超时')
    await page.get('form').trigger('submit')
    expect(mock.position).not.toHaveBeenCalled()
    expect(page.get('dialog').text()).not.toContain('暂无派工任务')
    await page.get('dialog .refresh').trigger('click')
    await flushPromises()
    expect(page.get('dialog').text()).toContain('暂无派工任务')
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(mock.submit).toHaveBeenCalledExactlyOnceWith(location, '"A"', 'evening', [])
    expect(page.get('.receipt').text()).not.toContain('报工已提交')
  })
  it('仅同单同产品同工序的不同部位补上名称，数量框也可按部位区分', async () => {
    mock.assignments.mockResolvedValueOnce([
      { ...task, display_name: '左侧' }, { ...task, assignment_id: 'b', display_name: '安装椅背 · 右侧' },
      { ...task, assignment_id: 'c', product_name: '休闲椅', display_name: '椅背' },
    ])
    const page = await open()
    await page.get('#tab-evening').trigger('click')
    await page.get('.punch-button').trigger('click'); await flushPromises()
    expect(page.findAll('.assignment-summary label').map(el => el.text())).toEqual(['安装椅背 · 左侧', '安装椅背 · 右侧', '安装椅背'])
    expect(page.get('#punch-b').attributes('aria-label')).toContain('安装椅背 · 右侧')
  })
  it('ERP已签时段普通员工隐藏按钮，特许重复按后台权限，保留企微认定的类型', async () => {
    const records = [{ time: receipt.time, kind: '上班打卡', erp_shift: 'evening', location: '厂区', exception: '' }]
    mock.read.mockResolvedValueOnce({ ...state, can_repeat: false, records })
    const ordinary = await open()
    expect(ordinary.get('#tab-evening').attributes('aria-selected')).toBe('true')
    expect(ordinary.find('.punch-button').exists()).toBe(false)
    expect(ordinary.get('.records').text()).toContain('企微类型 · 上班打卡')
    mock.read.mockResolvedValueOnce({ ...state, can_repeat: true, records })
    const allowed = await open()
    expect(allowed.get('.punch-button').text()).toContain('再次下班打卡')
  })
  it('仅以企微记录归类，缺卡不会伪造完成时间，其他类型保持可见', async () => {
    mock.read.mockResolvedValueOnce({ ...state, records: [
      { time: '2026-11-28T08:12:01+08:00', kind: '上班打卡', exception: '迟到', location: '东门' },
      { time: '2026-11-28T10:00:00+08:00', kind: '其他打卡', exception: '', location: '厂区' },
      { time: '2026-11-28T17:00:00+08:00', kind: '下班打卡', exception: '未打卡', location: '' },
    ] })
    const page = await open()
    expect(page.get('.scene-clock').text()).toContain('08:12')
    expect(page.get('.records').text()).toContain('迟到')
    expect(page.get('.records').text()).toContain('其他打卡')
    await page.get('#tab-evening').trigger('click')
    expect(page.get('.state').text()).toBe('未打卡')
    expect(page.get('.records').text()).not.toContain('17:00:00')
    expect(mock.position).not.toHaveBeenCalled()
  })
})
