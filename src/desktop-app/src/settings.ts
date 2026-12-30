import fs from 'node:fs'

interface Settings {
  bounds?: unknown
  maximized: boolean
  zoom: number
  trayHintShown: boolean
  autoStartInitialized: boolean
  showRobot: boolean
  robotPosition?: unknown
}

export function openSettings(file: string) {
  const value: Settings = {
    maximized: false, zoom: 1, trayHintShown: false, autoStartInitialized: false, showRobot: true
  }
  try {
    const saved = JSON.parse(fs.readFileSync(file, 'utf8'))
    if (saved && typeof saved === 'object') {
      value.bounds = saved.bounds // 还原时结合当前屏幕校验
      value.maximized = saved.maximized === true
      value.trayHintShown = saved.trayHintShown === true
      value.autoStartInitialized = saved.autoStartInitialized === true
      value.showRobot = saved.showRobot !== false
      value.robotPosition = saved.robotPosition
      if (typeof saved.zoom === 'number' && saved.zoom >= 0.5 && saved.zoom <= 3) value.zoom = saved.zoom
    }
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== 'ENOENT') console.warn('无法读取本机设置，将使用默认值')
  }

  return {
    value,
    save(change: Partial<Settings>) {
      Object.assign(value, change)
      try {
        fs.writeFileSync(file, JSON.stringify(value) + '\n', { mode: 0o600 })
      } catch {
        console.warn('本机设置仅在本次运行中有效')
      }
    }
  }
}

export type LocalSettings = ReturnType<typeof openSettings>
