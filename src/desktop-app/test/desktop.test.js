'use strict'

const test = require('node:test')
const assert = require('node:assert/strict')
const { EventEmitter } = require('node:events')
const { pathToFileURL } = require('node:url')
const { existsSync } = require('node:fs')
const path = require('node:path')
const origin = 'https://erp.example.com'
const area = { x: 0, y: 0, width: 1600, height: 850 }
const idle = { face: 'idle', count: 3 }

function contents(url) {
  const sent = []
  const mainFrame = { url, send: (...args) => sent.push(args), isDestroyed: () => false }
  return Object.assign(new EventEmitter(), {
    mainFrame, sent, ipc: new EventEmitter(), isDestroyed: () => false, getURL: () => mainFrame.url,
    setWindowOpenHandler(handler) { this.popup = handler }
  })
}

function setup(t, saved = {}) {
  t.mock.timers.enable({ apis: ['setInterval', 'setTimeout', 'Date'], now: 100_000 })
  const notices = []
  const robots = []
  const powerMonitor = new EventEmitter()
  const cursor = { x: 1200, y: 710 }
  const screen = Object.assign(new EventEmitter(), {
    getAllDisplays: () => [{ workArea: area }],
    getPrimaryDisplay: () => ({ workArea: area }),
    getCursorScreenPoint: () => ({ ...cursor })
  })
  const session = {
    webRequest: { onBeforeRequest() {} },
    setPermissionRequestHandler() {}, setPermissionCheckHandler() {}
  }
  let menu
  class Notification extends EventEmitter {
    constructor(options) { super(); this.options = options }
    show() { notices.push(this) }
    close() { this.closed = true; this.emit('close', { reason: 'applicationHidden' }) }
    static isSupported() { return true }
  }
  class BrowserWindow extends EventEmitter {
    webContents = contents('about:blank')
    visible = false
    constructor(options) {
      super()
      robots.push(this)
      this.options = options
      this.setPosition(options.x, options.y)
      this.webContents.session = session
    }
    isDestroyed() { return !!this.destroyed }
    destroy() { this.destroyed = true; this.emit('closed') }
    showInactive() { this.visible = true }
    isVisible() { return this.visible }
    hide() { this.visible = false }
    setPosition(x, y) { this.position = [x, y] }
    getPosition() { return this.position }
    async loadFile(file) {
      assert.equal(existsSync(file), true)
      this.webContents.mainFrame.url = pathToFileURL(file).href
      this.webContents.emit('did-finish-load')
    }
  }
  const electron = {
    app: { isPackaged: false }, powerMonitor, screen, Notification, BrowserWindow,
    session: { fromPartition: () => session },
    Menu: { buildFromTemplate: items => ({ popup() { menu = items } }) }
  }
  const id = require.resolve('electron')
  require.cache[id] = { exports: electron }
  t.after(() => {
    delete require.cache[id]
    for (const name of ['desktop', 'robot', 'tray']) delete require.cache[path.resolve('dist-js', name + '.js')]
  })
  const wc = contents(origin + '/home')
  const win = Object.assign(new EventEmitter(), {
    webContents: wc, visible: true, minimized: false, opened: 0,
    isVisible: () => win.visible, isMinimized: () => win.minimized, isDestroyed: () => false
  })
  const open = () => {
    win.opened++
    win.visible = true
    win.minimized = false
    win.emit('show')
  }
  const settings = { value: { showRobot: true, ...saved }, save(change) { Object.assign(this.value, change) } }
  assert.ok(existsSync('dist-js/desktop.js'), '主窗口尚未连接电脑端')
  const { connectDesktop } = require('../dist-js/desktop')
  const refresh = connectDesktop(win, origin, settings, open)
  const send = (name, value, from = wc) => wc.ipc.emit('erp:' + name, { sender: from, senderFrame: from.mainFrame }, value)
  const hide = () => { win.visible = false; win.emit('hide') }
  const drag = (phase, from = robots[0].webContents) =>
    robots[0].webContents.ipc.emit('robot:pointer', { sender: from, senderFrame: from.mainFrame }, phase)
  return { win, wc, send, hide, drag, robots, cursor, screen, powerMonitor, notices, settings, refresh, menu: () => menu }
}

test('收起仍每 30 秒一次，唤醒/解锁不连发，关闭后定时器和监听均停止', t => {
  const { wc, win, powerMonitor, hide } = setup(t)
  hide()
  t.mock.timers.tick(29_999)
  assert.deepEqual(wc.sent, [])
  t.mock.timers.tick(1)
  t.mock.timers.tick(5_000)
  powerMonitor.emit('resume')
  t.mock.timers.tick(4_999)
  powerMonitor.emit('unlock-screen')
  assert.deepEqual(wc.sent, [['erp:heartbeat'], ['erp:heartbeat']])
  t.mock.timers.tick(1)
  powerMonitor.emit('unlock-screen')
  assert.equal(wc.sent.length, 3)
  wc.mainFrame.url = 'https://open.work.weixin.qq.com/'
  t.mock.timers.tick(30_000)
  wc.mainFrame.url = origin + '/login?redirect=/'
  t.mock.timers.tick(30_000)
  win.emit('closed')
  wc.mainFrame.url = origin + '/'
  t.mock.timers.tick(90_000)
  assert.equal(wc.sent.length, 3)
  assert.equal(powerMonitor.listenerCount('resume'), 0)
  assert.equal(powerMonitor.listenerCount('unlock-screen'), 0)
})

test('主窗口以外、旧 frame、登录页、参数错误一律不弹、不创建机器人', t => {
  const { send, wc, hide, notices, robots } = setup(t)
  hide()
  const notice = { key: 'a', text: '有变更' }
  send('notify', notice, contents(origin))
  send('robot', idle, contents(origin))
  wc.ipc.emit('erp:notify', { sender: wc, senderFrame: { url: origin } }, notice)
  for (const url of [origin + '/login', origin + '.other/home']) {
    wc.mainFrame.url = url
    send('notify', notice)
    send('robot', idle)
  }
  wc.mainFrame.url = origin + '/home'
  for (const value of [null, 0, {}, { key: 1, text: 'a' }, { key: 'x', text: '\r\n' },
    { key: 'x'.repeat(65), text: 'a' }, { key: 'x', text: 'a'.repeat(101) }]) send('notify', value)
  for (const value of [{}, [], { face: '../idle', count: 0 }, ...[-1, NaN, 0.1, '3', 10000].map(count => ({
    face: 'idle', count
  }))]) send('robot', value)
  assert.equal(notices.length, 0)
  assert.equal(robots.length, 0)
})

test('只弹一行，超时进通知中心仍能点，点击只打开主窗口并原样送回编号', t => {
  const { send, wc, win, notices } = setup(t)
  const key = 'a'.repeat(64)
  send('notify', { key, text: '更\r\n新', body: '保密' })
  assert.equal(notices[0].options.title, '海趣 ERP')
  assert.equal(notices[0].options.body, '更新')
  assert.equal(path.basename(notices[0].options.icon), 'icon.ico')
  notices[0].emit('close', { reason: 'timedOut' })
  notices[0].emit('click')
  notices[0].emit('click')
  assert.equal(win.opened, 1)
  assert.deepEqual(wc.sent, [['erp:notice-click', key]])
})

test('长期开着的提醒数量有界，换人、刷新、站内换页、渲染进程退出都清掉旧提醒', t => {
  const { wc, win, notices, send } = setup(t)
  for (let i = 0; i < 150; i++) {
    send('notify', { key: String(i), text: '示例' })
    notices.at(-1).emit('close', { reason: 'timedOut' })
  }
  assert.ok(notices.filter(n => !n.closed).length <= 20)
  for (const reset of [
    () => send('robot', null),
    () => wc.emit('did-navigate', {}, origin + '/'),
    () => wc.emit('did-navigate-in-page', {}, origin + '/orders', true),
    () => wc.emit('render-process-gone')
  ]) {
    send('notify', { key: 'test', text: '示例' })
    reset()
    assert.ok(notices.every(n => n.closed))
    notices.at(-1).emit('click')
  }
  assert.equal(win.opened, 0)
})

test('登录过期本身不含业务信息，跳到登录页后仍可点开窗口，不发送旧消息编号', t => {
  const { wc, win, notices, send } = setup(t)
  send('notify', { key: 'a', text: '单据有变更' })
  send('notify', { key: 'expired', text: '登录已过期，请重新登录' })
  send('robot', null)
  wc.mainFrame.url = origin + '/login'
  wc.emit('did-navigate-in-page', {}, wc.mainFrame.url, true)
  assert.ok(notices[0].closed)
  assert.ok(!notices[1].closed)
  notices[1].emit('click')
  assert.equal(win.opened, 1)
  assert.deepEqual(wc.sent, [])
})

test('最小化才显示隔离的本地小窗，恢复和退出收起，右键关闭和托盘重开共用设置', t => {
  const { send, win, robots, settings, menu, refresh } = setup(t)
  send('robot', idle)
  assert.equal(robots.length, 0)
  win.minimized = true
  win.emit('minimize')
  const robot = robots[0]
  const { webPreferences } = robot.options
  assert.equal(webPreferences.sandbox, true)
  assert.equal(webPreferences.contextIsolation, true)
  assert.equal(webPreferences.nodeIntegration, false)
  assert.equal(robot.options.focusable, false)
  assert.equal(robot.options.skipTaskbar, true)
  assert.equal(robot.options.transparent, true)
  assert.equal(robot.options.frame, false)
  assert.equal(robot.options.alwaysOnTop, true)
  assert.equal(robot.visible, true)
  assert.equal(robot.webContents.popup({ url: origin }).action, 'deny')
  assert.match(robot.webContents.getURL(), /^file:/)
  assert.ok(robot.position[1] + robot.options.height <= area.height)
  assert.deepEqual(robot.webContents.sent.at(-1).slice(0, 2), ['robot:state', idle])
  robot.webContents.emit('context-menu')
  menu().find(item => item.label === '不显示机器人').click()
  assert.equal(settings.value.showRobot, false)
  assert.equal(robot.visible, false)
  settings.save({ showRobot: true })
  refresh()
  assert.equal(robot.visible, true)
  win.minimized = false
  win.emit('restore')
  assert.equal(robot.visible, false)
  win.emit('closed')
  assert.equal(robot.destroyed, true)
})

test('只接收本地页面拖动，松手记位置不触发点击，拔屏后回主屏，点击才打开', t => {
  const { wc, win, robots, send, hide, drag, cursor, settings, screen } = setup(t, { robotPosition: { x: 300, y: 400 } })
  hide()
  send('robot', { face: 'answered', count: 9999 })
  const robot = robots[0]
  assert.deepEqual(robot.position, [300, 400])
  drag('down', wc)
  drag('up', wc)
  drag('down')
  cursor.x -= 100
  cursor.y += 22
  drag('move')
  drag('up')
  assert.equal(win.opened, 0)
  assert.deepEqual(settings.value.robotPosition, { x: 200, y: 422 })
  assert.deepEqual(robot.position, [200, 422])
  robot.setPosition(-500, 10)
  screen.emit('display-removed')
  assert.ok(robot.position[0] > 1400 && robot.position[1] > 660)
  drag('down')
  drag('up')
  assert.equal(win.opened, 1)
  assert.deepEqual(wc.sent, [['erp:robot-click']])
  assert.equal(robot.visible, false)
  hide()
  send('robot', null)
  assert.equal(robot.visible, false)
  drag('down')
  drag('up')
  assert.equal(win.opened, 1)
})
