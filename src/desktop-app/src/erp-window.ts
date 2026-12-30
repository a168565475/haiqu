import { app, BrowserWindow, dialog, Menu, screen, session, shell } from 'electron'
import path from 'node:path'
import {
  canOpenChild, exitController, isErpUrl, navigationFor, nextZoom, shortcutFor, trustedFrame, windowBounds
} from './rules'
import type { LocalSettings } from './settings'
import { webVersions } from './web-version'

const PARTITION = 'persist:haiqu-erp'

export function showWindow(win: BrowserWindow) {
  if (win.isDestroyed()) return
  if (win.isMinimized()) win.restore()
  if (!win.isVisible() && !visibleBounds(win.getNormalBounds())) {
    const maximized = win.isMaximized()
    if (maximized) win.unmaximize()
    win.setBounds(primaryBounds())
    if (maximized) win.maximize()
  }
  win.show()
  win.focus()
}

function permissions(origin: string) {
  const ses = session.fromPartition(PARTITION)
  const allowed = (wc: Electron.WebContents | null, permission: string, url: string) =>
    permission === 'clipboard-sanitized-write' && !!wc && isErpUrl(wc.getURL(), origin) && isErpUrl(url, origin)
  ses.setPermissionCheckHandler((wc, permission, url) => allowed(wc, permission, url))
  ses.setPermissionRequestHandler((wc, permission, done, details) =>
    done(allowed(wc, permission, details.requestingUrl)))
  ses.setDevicePermissionHandler(() => false)
  ses.setDisplayMediaRequestHandler((_request, respond) => respond({}))
  // 不指定下载路径，保留 Electron 默认的系统“另存为”。
}

function openExternal(url: string) {
  void shell.openExternal(new URL(url).href).catch(() =>
    dialog.showMessageBox({ message: '系统打不开这个链接' }))
}

function contextMenu(win: BrowserWindow) {
  const wc = win.webContents
  wc.on('context-menu', (_event, params) => {
    const items: Electron.MenuItemConstructorOptions[] = []
    const flags = params.editFlags
    if (params.isEditable) {
      items.push(
        { label: '剪切', enabled: flags.canCut, click: () => wc.cut() },
        { label: '复制', enabled: flags.canCopy, click: () => wc.copy() },
        { label: '粘贴', enabled: flags.canPaste, click: () => wc.paste() },
        { label: '全选', enabled: flags.canSelectAll, click: () => wc.selectAll() }
      )
    } else if (params.selectionText) {
      items.push({ label: '复制', click: () => wc.copy() })
    }
    if (params.hasImageContents) {
      items.push({ label: '复制图片', click: () => wc.copyImageAt(params.x, params.y) })
    }
    if (items.length) Menu.buildFromTemplate(items).popup({ window: win })
  })
}

function shortcuts(wc: Electron.WebContents, settings: LocalSettings) {
  wc.on('did-finish-load', () => wc.setZoomFactor(settings.value.zoom))
  wc.on('before-input-event', (event, input) => {
    const action = shortcutFor(input)
    if (!action) return
    event.preventDefault()
    if (action === 'refresh') {
      if (!input.isAutoRepeat) wc.reload()
      return
    }
    const zoom = nextZoom(wc.getZoomFactor(), action)
    wc.setZoomFactor(zoom)
    settings.save({ zoom })
  })
}

// 首次打开，或用户已经离开原文档、整页重载遇到维护页时重试。业务页断网不刷新。
function homePage(win: BrowserWindow, origin: string) {
  const wc = win.webContents
  let timer: NodeJS.Timeout | undefined
  let target = origin + '/'
  let opening = false
  let waiting = false
  let appUrl: string | undefined
  let checking: string | undefined
  const offline = '<!doctype html><html lang="zh-CN"><meta charset="utf-8">' +
    '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">' +
    '<title>连不上 ERP</title><style>body{text-align:center;margin:30vh auto;font:18px system-ui;color:#203247}' +
    'a{display:inline-block;padding:10px 28px;border-radius:7px;background:#1464bc;color:white;text-decoration:none}</style>' +
    '<h2>连不上 ERP</h2><a href="' + origin + '/">重试</a></html>'

  async function load() {
    clearTimeout(timer)
    waiting = false
    opening = true
    try {
      await win.loadURL(target)
    } catch (error) {
      const { code, errno } = error as NodeJS.ErrnoException
      if (code !== 'ERR_ABORTED' && errno !== -3) await disconnected(target)
    }
  }

  async function disconnected(url: string) {
    if (waiting || win.isDestroyed()) return
    target = url
    waiting = true
    checking = undefined
    try {
      await win.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(offline))
    } catch {
      if (win.isDestroyed() || !waiting) return
      console.warn('无法显示重试页')
    }
    if (waiting && !win.isDestroyed()) timer = setTimeout(load, 10_000)
  }

  wc.on('will-navigate', event => {
    if (!waiting || !isErpUrl(event.url, origin)) return
    event.preventDefault()
    void load()
  })
  wc.on('did-navigate-in-page', (_event, url, mainFrame) => {
    if (mainFrame && appUrl) appUrl = url
  })
  wc.on('did-navigate', (_event, url, status) => {
    // 选“留下”时不会提交新文档。扫码跳转、旧版和附件没有 app 节点也照常打开。
    const reload = url === appUrl
    checking = reload || (opening && url === target) ? url : undefined
    if ((opening || reload) && status >= 500 && isErpUrl(url, origin)) void disconnected(url)
    appUrl = undefined
    opening = false
  })
  win.once('closed', () => clearTimeout(timer))
  return {
    load,
    ready(hasApp: boolean) {
      if (waiting) return
      if (hasApp) appUrl = wc.getURL()
      else if (checking) void disconnected(checking)
      checking = undefined
    }
  }
}

function visibleBounds(saved: unknown) {
  return windowBounds(saved, screen.getAllDisplays().map(display => display.workArea))
}

function primaryBounds() {
  const area = screen.getPrimaryDisplay().workArea
  const width = Math.min(area.width, 1360)
  const height = Math.min(area.height, 900)
  return {
    x: area.x + Math.floor((area.width - width) / 2),
    y: area.y + Math.floor((area.height - height) / 2),
    width, height
  }
}

export function createErpWindow(origin: string, settings: LocalSettings, onHidden: () => void) {
  permissions(origin)
  const exit = exitController()
  const windows = new Set<BrowserWindow>()
  const watchVersion = webVersions(origin)
  const erpPage = (url: string) => isErpUrl(url, origin)
  const webPreferences: Electron.WebPreferences = {
    partition: PARTITION, contextIsolation: true, sandbox: true, nodeIntegration: false, webSecurity: true,
    devTools: !app.isPackaged, preload: path.join(__dirname, 'preload.js'),
    additionalArguments: ['--erp-origin=' + origin]
  }
  const main = new BrowserWindow({
    ...(visibleBounds(settings.value.bounds) ?? primaryBounds()), show: false, title: '海趣 ERP',
    // 开机收在托盘时，第一页的 visibilityState 也应是 hidden。
    paintWhenInitiallyHidden: false,
    webPreferences: { ...webPreferences, additionalArguments: ['--erp-origin=' + origin, '--erp-main'] }
  })
  const home = homePage(main, origin)

  function connect(win: BrowserWindow) {
    const id = win.id
    const wc = win.webContents
    windows.add(win)
    let stopWatching: (() => void) | undefined
    wc.on('did-navigate', () => {
      stopWatching?.()
      stopWatching = undefined
    })
    wc.ipc.on('erp:page-ready', (event, hasApp: unknown) => {
      if (typeof hasApp !== 'boolean' || stopWatching || !windows.has(win) || !trustedFrame(event, wc, erpPage)) return
      if (win === main) home.ready(hasApp)
      if (!hasApp) return
      const frame = event.senderFrame
      if (!frame) return
      stopWatching = watchVersion(() => {
        if (windows.has(win) && !wc.isDestroyed() && !frame.isDestroyed() &&
            frame === wc.mainFrame && erpPage(frame.url)) frame.send('erp:new-version')
      })
    })
    win.once('closed', () => {
      stopWatching?.()
      windows.delete(win)
      if (exit.childClosed(id)) setImmediate(() => app.quit())
    })
    // 关机查询可能被用户取消，只有 session-end 才表示系统确定要结束会话。
    win.on('session-end', () => exit.endSession())
    wc.on('will-prevent-unload', event => {
      if (!exit.endingSession) {
        showWindow(win)
        const choice = dialog.showMessageBoxSync(win, {
          message: '还有没保存的内容', buttons: ['留下', '离开'], defaultId: 0, cancelId: 0
        })
        if (choice !== 1) {
          exit.stay()
          return
        }
      }
      // 此事件的 preventDefault 表示忽略网页的阻止请求，允许离开。
      event.preventDefault()
    })

    function navigate(event: Electron.Event, url: string) {
      const action = navigationFor(url, origin)
      if (action === 'stay') return
      event.preventDefault()
      if (action === 'external') openExternal(url)
    }
    wc.on('will-navigate', event => navigate(event, event.url))
    wc.on('will-redirect', event => {
      if (event.isMainFrame) navigate(event, event.url)
    })
    wc.setWindowOpenHandler(({ url }) => {
      if (canOpenChild(url, wc.getURL(), origin)) {
        return { action: 'allow', overrideBrowserWindowOptions: { autoHideMenuBar: true, webPreferences } }
      }
      if (navigationFor(url, origin) === 'external') openExternal(url)
      return { action: 'deny' }
    })
    wc.on('did-create-window', connect)
    contextMenu(win)
    shortcuts(wc, settings)
  }

  connect(main)
  // Windows 上对隐藏窗口调用 maximize 可能直接弹出，推迟到首次显示。
  let shown = false
  main.once('show', () => {
    shown = true
    if (settings.value.maximized) main.maximize()
  })
  function saveWindow() {
    if (shown) settings.save({ bounds: main.getNormalBounds(), maximized: main.isMaximized() })
  }
  main.on('query-session-end', saveWindow)
  main.on('close', event => {
    saveWindow()
    if (!exit.hideOnClose()) return
    event.preventDefault()
    main.hide()
    onHidden()
  })
  app.on('before-quit', event => {
    const child = [...windows].find(win => win !== main && !win.isDestroyed())
    const action = exit.request(child?.id)
    if (action === 'quit') return
    event.preventDefault()
    if (action === 'close-child') child?.close()
  })
  void home.load()
  return main
}
