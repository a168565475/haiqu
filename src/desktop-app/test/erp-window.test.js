'use strict'

const test = require('node:test')
const assert = require('node:assert/strict')
const { EventEmitter } = require('node:events')
const { setImmediate: flush } = require('node:timers/promises')
const origin = 'https://erp.example.com'
const primary = { x: 0, y: 0, width: 1920, height: 1080 }

// 只模拟窗口边界，按 Electron 事件顺序检查实际监听器，不启动 Electron 或访问站点。
function setup(t, firstLoadError) {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval'] })
  t.mock.method(globalThis, 'fetch', async () => { throw new Error('offline') })
  const app = new EventEmitter()
  const session = {
    setPermissionCheckHandler() {}, setPermissionRequestHandler() {},
    setDevicePermissionHandler() {}, setDisplayMediaRequestHandler() {}
  }
  const loads = []
  const wc = Object.assign(new EventEmitter(), {
    ipc: new EventEmitter(), mainFrame: { url: origin + '/' },
    isDestroyed: () => false, getURL: () => wc.mainFrame.url,
    setWindowOpenHandler(handler) { this.popup = handler }
  })
  class BrowserWindow extends EventEmitter {
    constructor(options) {
      super()
      this.options = options
    }
    id = 1
    webContents = wc
    bounds = primary
    visible = true
    getNormalBounds() { return this.bounds }
    setBounds(bounds) { this.bounds = bounds }
    isDestroyed() { return false }
    isVisible() { return this.visible }
    isMaximized() { return false }
    isMinimized() { return false }
    show() { this.visible = true }
    hide() { this.visible = false }
    focus() {}
    async loadURL(url) {
      loads.push(url)
      if (loads.length === 1 && firstLoadError) throw firstLoadError
    }
  }
  const electron = {
    app, BrowserWindow, session: { fromPartition: () => session },
    screen: { getAllDisplays: () => [{ workArea: primary }], getPrimaryDisplay: () => ({ workArea: primary }) },
    dialog: { showMessageBoxSync: () => 0 }
  }
  const id = require.resolve('electron')
  const source = require.resolve('../dist-js/erp-window')
  require.cache[id] = { exports: electron }
  t.after(() => {
    delete require.cache[id]
    delete require.cache[source]
  })
  const { createErpWindow, showWindow } = require(source)
  const win = createErpWindow(origin, { value: {}, save() {} }, () => {})
  function commit(url, code, hasApp) {
    wc.mainFrame = { url }
    wc.emit('did-navigate', {}, url, code)
    wc.ipc.emit('erp:page-ready', { sender: wc, senderFrame: wc.mainFrame }, hasApp)
  }
  return { win, wc, app, loads, commit, showWindow }
}

test('开机收起时网页能看到真实可见性，ERP 子窗口不继承主窗口的消息接口', t => {
  const { win, wc } = setup(t)
  assert.equal(win.options.paintWhenInitiallyHidden, false)
  assert.equal(win.options.webPreferences.additionalArguments.includes('--erp-main'), true)
  const child = wc.popup({ url: origin + '/orders' }).overrideBrowserWindowOptions
  assert.deepEqual(child.webPreferences.additionalArguments, ['--erp-origin=' + origin])
})

test('首次离线可手动重试，成功后不再自动加载，旧页面不需要 app 节点', async t => {
  const { wc, loads, commit } = setup(t, new Error('offline'))
  await flush()
  assert.match(decodeURIComponent(loads.at(-1)), /连不上 ERP/)
  let prevented = false
  wc.emit('will-navigate', { url: origin + '/', preventDefault: () => { prevented = true } })
  assert.equal(prevented, true)
  assert.equal(loads.at(-1), origin + '/')
  commit(origin + '/', 200, true)
  commit(origin + '/old/', 200, false)
  commit(origin + '/old/', 200, false)
  t.mock.timers.tick(30000)
  assert.equal(loads.length, 3)
})

test('扫码跳转打断首次加载时不覆盖扫码页', async t => {
  const { wc, loads } = setup(t, Object.assign(new Error('跳转'), { code: 'ERR_ABORTED' }))
  wc.emit('did-navigate', {}, 'https://login.work.weixin.qq.com/', 200)
  await flush()
  t.mock.timers.tick(30000)
  assert.equal(loads.length, 1)
})

test('Windows 关机查询被取消后仍能选留下，下次关闭收托盘；正式结束会话不拦截', t => {
  const { win, wc, app } = setup(t)
  let allowed = false
  let hidden = false
  win.emit('query-session-end')
  app.emit('before-quit', {})
  const leave = () => wc.emit('will-prevent-unload', { preventDefault: () => { allowed = true } })
  leave()
  assert.equal(allowed, false)
  win.emit('close', { preventDefault: () => { hidden = true } })
  assert.equal(hidden, true)
  assert.equal(win.isVisible(), false)
  win.emit('session-end')
  leave()
  assert.equal(allowed, true)
})

test('收进托盘后拔掉副屏，重新打开时回到主屏', t => {
  const { win, showWindow } = setup(t)
  win.hide()
  win.bounds = { ...primary, x: -1920 }
  showWindow(win)
  assert.equal(win.isVisible(), true)
  assert.ok(win.bounds.x >= 0 && win.bounds.x + win.bounds.width <= primary.width)
})

for (const status of [200, 503]) {
  test('用户整页刷新遇到 ' + status + ' 维护页，十秒后重试原路由，未离开业务页面时不重试', async t => {
    const { wc, loads, commit } = setup(t)
    const target = origin + '/orders?tab=1'
    commit(origin + '/', 200, true)
    await flush()
    wc.mainFrame.url = target
    wc.emit('did-navigate-in-page', {}, target, true)
    wc.emit('will-prevent-unload', { preventDefault: () => assert.fail('选留下不应离开') })
    t.mock.timers.tick(600_000)
    await flush()
    assert.equal(loads.length, 1)
    commit(target, status, false)
    await flush()
    assert.match(decodeURIComponent(loads.at(-1)), /连不上 ERP/)
    t.mock.timers.tick(9999)
    assert.equal(loads.length, 2)
    t.mock.timers.tick(1)
    assert.equal(loads.at(-1), target)
    commit(target, 200, true)
    await flush()
    t.mock.timers.tick(30000)
    assert.equal(loads.length, 3)
  })
}
