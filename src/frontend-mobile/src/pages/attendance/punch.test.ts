import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import PunchPage from './punch.vue'

const mock = vi.hoisted(() => ({ read: vi.fn(), submit: vi.fn(), position: vi.fn(), inWeCom: vi.fn(), verify: vi.fn() }))
vi.mock('@/api/attendancePunch', () => ({ getPunchStatus: mock.read, submitPunch: mock.submit }))
vi.mock('@/utils/wecomLocation', () => ({ getCurrentPunchLocation: mock.position }))
vi.mock('@/utils/wecom', () => ({ isWeComBrowser: mock.inWeCom, startWeComLogin: mock.verify }))
const state = { etag: '"A"', date: '2026-11-28', employee_name: '王明', locations: [{ name: '厂区', detail: '厂区东门' }], records: [], blocked_reason: '' }
const location = { latitude: 29, longitude: 120 }
const receipt = { time: '2026-11-28T09:00:00+08:00', location: '厂区' }
const pages: ReturnType<typeof mount>[] = []
async function open() {
  const view = mount(PunchPage)
  pages.push(view)
  await flushPromises()
  return view
}
beforeEach(() => {
  sessionStorage.clear()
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
    expect(mock.submit).toHaveBeenCalledExactlyOnceWith(location, '"A"')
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
  it('体验、切换时段和取消不定位；下班非负整件确认后仍只发定位和版本', async () => {
    HTMLDialogElement.prototype.showModal = function () { this.open = true }
    HTMLDialogElement.prototype.close = function () { this.open = false }
    const page = await open()
    expect(page.get('.preview-link').attributes('href')).toBe('/static/previews/attendance-bb1e91c3c2bd1f27a7961b9b/index.html')
    await page.get('#tab-evening').trigger('click')
    await page.get('.punch-button').trigger('click')
    expect(page.get('dialog').attributes('open')).toBeDefined()
    expect(page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    await page.get('input').setValue('-1')
    expect(page.find('#quantity-hint').exists()).toBe(true)
    await page.get('input').setValue('1.5')
    expect(page.get('button[type="submit"]').attributes('disabled')).toBeDefined()
    await page.get('button[aria-label="取消"]').trigger('click')
    expect(mock.position).not.toHaveBeenCalled()
    await page.get('.punch-button').trigger('click')
    await page.get('input').setValue('0')
    expect(page.get('button[type="submit"]').attributes('disabled')).toBeUndefined()
    await page.get('form').trigger('submit')
    await flushPromises()
    expect(mock.submit).toHaveBeenCalledExactlyOnceWith(location, '"A"')
    expect(page.get('.records').text()).not.toContain('已打卡')
    await page.get('#tab-morning').trigger('click')
    expect(page.text()).not.toContain('打卡记录已提交至企业微信')
    expect(page.find('.receipt').exists()).toBe(false)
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
