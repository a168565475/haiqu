import { Notification, powerMonitor } from 'electron'
import path from 'node:path'
import { createRobot, robotState } from './robot'
import { isErpUrl, trustedFrame } from './rules'
import type { LocalSettings } from './settings'
import { assets } from './tray'

const MAX_NOTICES = 20

function readNotice(value: unknown) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return
  const { key, text } = value as { key: unknown, text: unknown }
  if (typeof key !== 'string' || !key.trim() || key.length > 128 || [...key].length > 64 ||
      typeof text !== 'string') return
  const line = text.replace(/[\r\n\u2028\u2029]/g, '').trim()
  if (!line || line.length > 200 || [...line].length > 100) return
  return { key, text: line }
}

export function connectDesktop(
  main: Electron.BrowserWindow, origin: string, settings: LocalSettings, open: () => void
) {
  const wc = main.webContents
  const notices = new Set<Notification>()
  let expired: Notification | undefined
  const login = (url: string) => /^\/login\/?$/.test(new URL(url).pathname)
  const allowed = (url: string) => isErpUrl(url, origin) && !login(url)

  function currentFrame() {
    if (wc.isDestroyed()) return
    const frame = wc.mainFrame
    if (!frame.isDestroyed() && allowed(frame.url)) return frame
  }

  const robot = createRobot(main, settings, () => {
    const frame = currentFrame()
    if (!frame) return
    open()
    frame.send('erp:robot-click')
  })

  function dismiss(note: Notification) {
    notices.delete(note)
    if (note === expired) expired = undefined
    note.close()
  }

  function clear(keepExpiry = false) {
    robot.set(null)
    for (const note of notices) {
      if (!keepExpiry || note !== expired) dismiss(note)
    }
  }

  wc.ipc.on('erp:notify', (event, data: unknown) => {
    if (!trustedFrame(event, wc, allowed) || !Notification.isSupported()) return
    const notice = readNotice(data)
    if (!notice) return
    const { key, text } = notice
    // 仅这条无业务信息的提示需要跨越紧接着的登录跳转。
    const expiry = key === 'expired' && text === '登录已过期，请重新登录'
    if (expiry && expired) return
    if (notices.size >= MAX_NOTICES) dismiss(notices.values().next().value!)
    const note = new Notification({ title: '海趣 ERP', body: text, icon: path.join(assets, 'icon.ico') })
    notices.add(note)
    if (expiry) expired = note
    function forget() {
      if (note === expired) expired = undefined
      return notices.delete(note)
    }
    note.once('click', () => {
      if (!forget()) return
      if (expiry) return open()
      const frame = currentFrame()
      if (!frame) return
      open()
      frame.send('erp:notice-click', key)
    })
    note.once('close', event => {
      // Windows 弹窗超时后仍可从通知中心点击，也还需要在换人时主动 close。
      if (event.reason !== 'timedOut') forget()
    })
    note.once('failed', () => {
      forget()
      console.warn('无法显示系统提醒')
    })
    note.show()
  })
  wc.ipc.on('erp:robot', (event, data: unknown) => {
    if (!trustedFrame(event, wc, allowed)) return
    if (data === null) return clear(true)
    const state = robotState(data)
    if (state) robot.set(state)
  })
  wc.on('did-navigate', () => clear())
  wc.on('did-navigate-in-page', (_event, url, mainFrame) => {
    if (mainFrame) clear(isErpUrl(url, origin) && login(url))
  })
  wc.on('render-process-gone', () => clear())

  let last = -Infinity
  function heartbeat() {
    const now = Date.now()
    if (now >= last && now - last < 5000) return
    const frame = currentFrame()
    if (!frame) return
    last = now
    frame.send('erp:heartbeat')
  }
  const timer = setInterval(heartbeat, 30_000)
  powerMonitor.on('resume', heartbeat)
  powerMonitor.on('unlock-screen', heartbeat)
  main.once('closed', () => {
    clearInterval(timer)
    powerMonitor.off('resume', heartbeat)
    powerMonitor.off('unlock-screen', heartbeat)
    clear()
    robot.destroy()
  })
  return robot.refresh
}
