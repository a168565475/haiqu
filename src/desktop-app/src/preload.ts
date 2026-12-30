// 沙箱预加载脚本只能用 Electron 提供的模块，不载入项目代码。
const { contextBridge, ipcRenderer } = require('electron') as typeof import('electron')

if (process.isMainFrame && ['https:', 'http:'].includes(location.protocol) &&
    process.argv.includes('--erp-origin=' + location.origin)) {
  const callbacks = new Set<() => void>()
  let available = false
  ipcRenderer.once('erp:new-version', () => {
    available = true
    for (const callback of callbacks) callback()
    callbacks.clear()
  })
  function listen(channel: string, handler: (event: Electron.IpcRendererEvent, key?: unknown) => void) {
    ipcRenderer.on(channel, handler)
    return () => { ipcRenderer.removeListener(channel, handler) }
  }

  const main = {
    onHeartbeat(callback: () => void) {
      if (typeof callback !== 'function') return () => {}
      return listen('erp:heartbeat', () => callback())
    },
    onNoticeClick(callback: (key: string) => void) {
      if (typeof callback !== 'function') return () => {}
      return listen('erp:notice-click', (_, key) => {
        if (typeof key === 'string') callback(key)
      })
    },
    onRobotClick(callback: () => void) {
      if (typeof callback !== 'function') return () => {}
      return listen('erp:robot-click', () => callback())
    },
    notify(notice: { key: string, text: string }) {
      if (typeof notice?.key !== 'string' || typeof notice.text !== 'string') return
      ipcRenderer.send('erp:notify', { key: notice.key, text: notice.text })
    },
    setRobot(state: { face: string, count: number } | null) {
      if (state === null) ipcRenderer.send('erp:robot', null)
      else if (typeof state?.face === 'string' && typeof state.count === 'number') {
        ipcRenderer.send('erp:robot', { face: state.face, count: state.count })
      }
    }
  }
  contextBridge.exposeInMainWorld('erpDesktop', {
    version: 2,
    ...(process.argv.includes('--erp-main') ? main : {}),
    onNewVersion(callback: () => void) {
      if (typeof callback !== 'function') return () => {}
      if (available) callback()
      else callbacks.add(callback)
      return () => { callbacks.delete(callback) }
    }
  })
  window.addEventListener('DOMContentLoaded', () => {
    ipcRenderer.send('erp:page-ready', !!document.getElementById('app'))
  }, { once: true })
}
