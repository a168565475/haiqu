import { app, dialog, Menu } from 'electron'
import path from 'node:path'
import { connectDesktop } from './desktop'
import { createErpWindow, showWindow } from './erp-window'
import { canRegister, DEFAULT_URL, parseErpUrl } from './rules'
import { openSettings } from './settings'
import { startShellUpdates } from './shell-update'
import { APP_ID, assets, createTray } from './tray'

let main: Electron.BrowserWindow | undefined
let hidden = process.argv.includes('--hidden')

function open() {
  hidden = false
  if (main) showWindow(main)
}

function start() {
  const origin = parseErpUrl(app.isPackaged ? require('../config.json').origin : process.env.ERP_URL || DEFAULT_URL)
  const settings = openSettings(path.join(app.getPath('userData'), 'settings.json'))
  Menu.setApplicationMenu(null)
  if (process.platform === 'win32') {
    app.on('browser-window-created', (_event, win) => win.setIcon(path.join(assets, 'icon.ico')))
  }
  const windowsRelease = canRegister(process.platform, app.isPackaged, origin)
  const firstHide = createTray(settings, windowsRelease, open, () => refreshRobot())
  main = createErpWindow(origin, settings, firstHide)
  const refreshRobot = connectDesktop(main, origin, settings, open)
  if (!hidden) open()
  if (windowsRelease) {
    const stop = startShellUpdates(app.getPath('userData'))
    if (stop) app.once('will-quit', stop)
  }
}

if (!app.requestSingleInstanceLock()) {
  app.quit()
} else {
  if (process.platform === 'win32') app.setAppUserModelId(APP_ID)
  app.on('second-instance', (_event, argv) => {
    if (!argv.includes('--hidden')) open()
  })
  app.on('activate', open)
  app.whenReady().then(start).catch(error => {
    console.error(error)
    dialog.showErrorBox('海趣 ERP', '程序没能启动，请检查安装和本机设置')
    app.quit()
  })
}
