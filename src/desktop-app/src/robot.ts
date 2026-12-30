import { BrowserWindow, Menu, screen } from 'electron'
import path from 'node:path'
import { pathToFileURL } from 'node:url'
import { trustedFrame } from './rules'
import type { LocalSettings } from './settings'
import { assets } from './tray'

const SIZE = 80 // 64 的小助手，四边各给角标和阴影留 8
const faces = ['idle', 'thinking', 'answered', 'unread', 'offline']
interface State { face: string, count: number }

export function robotState(value: unknown): State | undefined {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return
  const { face, count } = value as State
  if (faces.includes(face) && Number.isInteger(count) && count >= 0 && count <= 9999) return { face, count }
}

function position(point: unknown) {
  if (point && typeof point === 'object') {
    const { x, y } = point as Electron.Point
    if (Number.isSafeInteger(x) && Number.isSafeInteger(y) && screen.getAllDisplays().some(({ workArea: a }) =>
      x >= a.x && x + SIZE <= a.x + a.width && y >= a.y && y + SIZE <= a.y + a.height)) return { x, y }
  }
  const a = screen.getPrimaryDisplay().workArea
  return { x: a.x + a.width - SIZE - 16, y: a.y + a.height - SIZE - 16 }
}

export function createRobot(main: BrowserWindow, settings: LocalSettings, open: () => void) {
  const page = path.join(assets, 'robot', 'index.html')
  const url = pathToFileURL(page).href
  let robot: BrowserWindow | undefined
  let ready = false
  let state: State | null = null
  let animate = false
  let drag: { start: Electron.Point, x: number, y: number, moved: boolean } | undefined

  function wanted() {
    return state && settings.value.showRobot && !main.isDestroyed() && (!main.isVisible() || main.isMinimized())
  }

  function place() {
    drag = undefined
    if (!robot || robot.isDestroyed()) return
    const [x, y] = robot.getPosition()
    const p = position({ x, y })
    if (p.x !== x || p.y !== y) robot.setPosition(p.x, p.y)
    settings.save({ robotPosition: p })
  }

  function pointer(win: BrowserWindow, phase: unknown) {
    if (phase === 'cancel') {
      if (drag) place()
      return
    }
    const point = screen.getCursorScreenPoint()
    if (phase === 'down') {
      const [x, y] = win.getPosition()
      drag = { start: point, x, y, moved: false }
      return
    }
    if (!drag || (phase !== 'up' && phase !== 'move')) return
    const dx = point.x - drag.start.x
    const dy = point.y - drag.start.y
    if (Math.hypot(dx, dy) >= 4) drag.moved = true
    if (drag.moved) win.setPosition(drag.x + dx, drag.y + dy)
    if (phase !== 'up') return
    if (drag.moved) place()
    else {
      drag = undefined
      open()
    }
  }

  function create() {
    const win = new BrowserWindow({
      ...position(settings.value.robotPosition), width: SIZE, height: SIZE,
      show: false, transparent: true, frame: false, resizable: false, focusable: false,
      skipTaskbar: true, alwaysOnTop: true, hasShadow: false, fullscreenable: false,
      webPreferences: {
        preload: path.join(__dirname, 'robot-preload.js'), partition: 'haiqu-robot',
        contextIsolation: true, sandbox: true, nodeIntegration: false, devTools: false
      }
    })
    robot = win
    const wc = win.webContents
    wc.setWindowOpenHandler(() => ({ action: 'deny' }))
    wc.on('will-navigate', event => event.preventDefault())
    wc.session.setPermissionCheckHandler(() => false)
    wc.session.setPermissionRequestHandler((_wc, _permission, respond) => respond(false))
    wc.session.webRequest.onBeforeRequest((details, done) => done({ cancel: !details.url.startsWith('file:') }))
    wc.ipc.on('robot:pointer', (event, phase: unknown) => {
      if (win === robot && win.isVisible() && wanted() && trustedFrame(event, wc, value => value === url)) {
        pointer(win, phase)
      }
    })
    wc.on('context-menu', () => {
      if (!wanted() || !win.isVisible() || wc.getURL() !== url) return
      Menu.buildFromTemplate([
        { label: '打开', click: () => { if (wanted()) open() } },
        { label: '不显示机器人', click: () => {
          settings.save({ showRobot: false })
          refresh()
        } }
      ]).popup({ window: win })
    })
    win.once('closed', () => {
      if (robot !== win) return
      robot = undefined
      ready = false
      drag = undefined
    })
    wc.once('did-finish-load', () => {
      if (win !== robot || wc.getURL() !== url) return
      ready = true
      refresh()
    })
    void win.loadFile(page).catch(() => {
      if (win.isDestroyed()) return
      console.warn('无法打开本地机器人页面')
      win.destroy()
    })
  }

  function refresh() {
    if (!wanted()) {
      drag = undefined
      if (robot?.isVisible()) {
        robot.hide()
        robot.webContents.mainFrame.send('robot:state', null)
      }
      return
    }
    if (!robot) return create()
    if (!ready) return
    robot.webContents.mainFrame.send('robot:state', state, animate)
    animate = false
    if (!robot.isVisible()) robot.showInactive()
  }

  main.on('hide', refresh)
  main.on('show', refresh)
  main.on('minimize', refresh)
  main.on('restore', refresh)
  screen.on('display-metrics-changed', place)
  screen.on('display-added', place)
  screen.on('display-removed', place)
  return {
    refresh,
    set(next: State | null) {
      if (!next || (next.face !== 'answered' && next.face !== 'unread')) animate = false
      else if (state?.face !== next.face || state.count === next.count) animate = true
      state = next
      refresh()
    },
    destroy() {
      screen.off('display-metrics-changed', place)
      screen.off('display-added', place)
      screen.off('display-removed', place)
      robot?.destroy()
    }
  }
}
