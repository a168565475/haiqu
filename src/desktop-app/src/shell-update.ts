import fs from 'node:fs'
import path from 'node:path'
import type { NsisUpdater } from 'electron-updater'

export function updateLog(file: string) {
  return (error: unknown) => {
    try {
      // 更新服务器未启用时可能返回整页 HTML。不要把正文、查询参数和堆栈写入日志。
      const message = error instanceof Error ? error.message : String(error)
      const summary = message.slice(0, 400).split(/[?#\r\n<]|rawData:/i, 1)[0]
      const line = new Date().toISOString() + ' 外壳更新失败 ' + summary + '\n'
      const size = fs.statSync(file, { throwIfNoEntry: false })?.size ?? 0
      const flag = size + Buffer.byteLength(line) > 1024 * 1024 ? 'w' : 'a'
      fs.writeFileSync(file, line, { flag, mode: 0o600 })
    } catch {
      // 日志目录不可写也不能阻塞用户操作。
      console.warn('无法写入外壳更新日志')
    }
  }
}

export function scheduleChecks(updater: NsisUpdater, report: (error: unknown) => void) {
  updater.logger = null
  updater.disableWebInstaller = true
  updater.autoDownload = true
  updater.autoRunAppAfterInstall = false
  // electron-updater 在 app 的 quit 事件才静默安装。退出被 beforeunload 取消时不会触发。
  updater.autoInstallOnAppQuit = true
  let lastError: unknown
  function failed(error: unknown) {
    // 更新器会先发 error 事件，再拒绝同一次检查或下载的 Promise。
    if (error !== lastError) report(error)
    lastError = error
  }
  updater.on('error', failed)
  async function check() {
    lastError = undefined
    try {
      const result = await updater.checkForUpdates()
      await result?.downloadPromise
    } catch (error) {
      failed(error)
    }
  }

  let daily: NodeJS.Timeout | undefined
  const first = setTimeout(() => {
    void check()
    daily = setInterval(check, 24 * 60 * 60_000)
  }, Math.floor(Math.random() * 2 * 60 * 60_000))
  return () => {
    clearTimeout(first)
    clearInterval(daily)
  }
}

export function startShellUpdates(userData: string) {
  const report = updateLog(path.join(userData, 'update.log'))
  try {
    // 使用打包生成的 app-update.yml。更新器自带独立会话，不使用 ERP 的登录 Cookie。
    const { NsisUpdater } = require('electron-updater') as typeof import('electron-updater')
    return scheduleChecks(new NsisUpdater(), report)
  } catch (error) {
    report(error)
    return undefined
  }
}
