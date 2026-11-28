import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import PunchPage from './punch.vue'

const mock = vi.hoisted(() => ({ read: vi.fn(), submit: vi.fn(), position: vi.fn(), inWeCom: vi.fn(), verify: vi.fn() }))
vi.mock('@/api/attendancePunch', () => ({ getPunchStatus: mock.read, submitPunch: mock.submit }))
vi.mock('@/utils/wecomLocation', () => ({ getCurrentPunchLocation: mock.position }))
vi.mock('@/utils/wecom', () => ({ isWeComBrowser: mock.inWeCom, startWeComLogin: mock.verify }))
const state = { etag: '"A"', employee_name: '王明', locations: [{ name: '厂区', detail: '厂区东门' }], records: [], blocked_reason: '' }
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
    expect(page.get('.location-header h1').text()).toBe('厂区')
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
    const appTitle = document.title
    const browser = await open()
    expect(document.title).toBe(appTitle)
    expect(browser.find('.location-header h1').exists()).toBe(false)
    expect(browser.get('.punch-button strong').text()).toBe('上下班打卡')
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
})
