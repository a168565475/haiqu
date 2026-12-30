import { app, Menu, nativeTheme, Notification, screen, Tray } from 'electron'
import path from 'node:path'
import { autoStartAction, trayIconFor } from './rules'
import type { LocalSettings } from './settings'

export const APP_ID = 'com.haiqu.erp.desktop'
export const assets = app.isPackaged
  ? path.join(process.resourcesPath, 'app.asar.unpacked', 'assets')
  : path.join(__dirname, '../assets')

const login = { path: process.execPath, args: ['--hidden'] }

function readLogin() {
  try {
    return app.getLoginItemSettings(login)
  } catch {
    console.warn('无法读取开机启动设置')
    return null
  }
}

function setLogin(enabled: boolean) {
  try {
    app.setLoginItemSettings({ ...login, name: APP_ID, openAtLogin: enabled, enabled })
  } catch {
    console.warn('无法更改开机启动设置')
  }
}

function trayIcon(tray?: Tray) {
  const bounds = process.platform === 'win32' ? tray?.getBounds() : null
  const display = bounds?.width && bounds.height ? screen.getDisplayMatching(bounds) : screen.getPrimaryDisplay()
  return path.join(assets, trayIconFor({
    systemDark: process.platform === 'win32' ? nativeTheme.shouldUseDarkColorsForSystemIntegratedUI : undefined,
    appDark: nativeTheme.shouldUseDarkColors, scaleFactor: display.scaleFactor
  }))
}

export function createTray(settings: LocalSettings, allowLogin: boolean, open: () => void, refreshRobot: () => void) {
  if (allowLogin && !settings.value.autoStartInitialized) {
    const system = readLogin()
    if (system) {
      if (autoStartAction(settings.value, system) === 'enable') setLogin(true)
      settings.save({ autoStartInitialized: true })
    }
  }

  let image = trayIcon()
  const tray = new Tray(image)
  function updateImage() {
    if (tray.isDestroyed()) return
    const current = trayIcon(tray)
    if (image === current) return
    tray.setImage(current)
    image = current
  }
  updateImage()
  nativeTheme.on('updated', updateImage)
  screen.on('display-metrics-changed', updateImage)
  screen.on('display-added', updateImage)
  screen.on('display-removed', updateImage)
  tray.setToolTip('海趣 ERP')
  tray.on('click', open)
  tray.on('right-click', () => {
    const system = allowLogin ? readLogin() : null
    tray.popUpContextMenu(Menu.buildFromTemplate([
      { label: '打开', click: open },
      {
        label: '显示机器人', type: 'checkbox', checked: settings.value.showRobot,
        click: item => {
          settings.save({ showRobot: item.checked })
          refreshRobot()
        }
      },
      {
        label: '开机自动启动', type: 'checkbox', enabled: !!system,
        checked: system?.executableWillLaunchAtLogin ?? false,
        click: item => {
          if (!system) return
          setLogin(item.checked)
          settings.save({ autoStartInitialized: true })
        }
      },
      { label: '退出', click: () => app.quit() },
      { type: 'separator' },
      { label: 'v' + app.getVersion(), enabled: false }
    ]))
  })
  app.once('will-quit', () => tray.destroy())

  let hint: Notification | undefined
  return function firstHide() {
    if (settings.value.trayHintShown || !Notification.isSupported()) return
    settings.save({ trayHintShown: true })
    hint = new Notification({ title: '海趣 ERP', body: '海趣 ERP 还开着，在右下角', icon: path.join(assets, 'icon.ico') })
    hint.on('click', open)
    hint.once('close', () => { hint = undefined })
    hint.once('failed', () => {
      hint = undefined
      console.warn('无法显示托盘提醒')
    })
    hint.show()
  }
}
