'use strict'

const test = require('node:test')
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { runInNewContext } = require('node:vm')
const { EventEmitter } = require('node:events')
const origin = 'https://erp.example.com'

function load(url, isMainFrame = true, mainWindow = true) {
  const world = {}
  const events = new EventEmitter()
  const ipcRenderer = new EventEmitter()
  const sent = []
  ipcRenderer.send = (...args) => sent.push(args)
  const contextBridge = { exposeInMainWorld(name, value) { world[name] = value } }
  runInNewContext(readFileSync(require.resolve('../dist-js/preload'), 'utf8'), {
    require(name) {
      assert.equal(name, 'electron')
      return { contextBridge, ipcRenderer }
    },
    process: { isMainFrame, argv: ['--erp-origin=' + origin, mainWindow ? '--erp-main' : ''] },
    location: new URL(url), window: { addEventListener: events.on.bind(events) },
    document: { getElementById: id => id === 'app' ? {} : null }
  })
  events.emit('DOMContentLoaded')
  return { world, sent, ipcRenderer }
}

test('只有 ERP 顶层页面有接口，扫码、blob、iframe 和离线页也不发送 IPC', () => {
  for (const [url, main] of [[origin, false], [origin + '.other'], ['https://open.work.weixin.qq.com'],
    ['blob:' + origin + '/id'], ['data:text/html,offline']]) {
    const { world, sent } = load(url, main)
    assert.equal(world.erpDesktop, undefined)
    assert.equal(sent.length, 0)
  }
})

test('主窗口只暴露第 2 版接口，取消后不回调，已知新版时晚登记也会立即收到', () => {
  const { world, sent, ipcRenderer } = load(origin + '/orders')
  const api = world.erpDesktop
  assert.deepEqual(Object.keys(api).sort(), [
    'notify', 'onHeartbeat', 'onNewVersion', 'onNoticeClick', 'onRobotClick', 'setRobot', 'version'
  ])
  assert.equal(api.version, 2)
  assert.deepEqual(sent, [['erp:page-ready', true]])
  const calls = []
  const stop = api.onNewVersion(() => calls.push('已取消'))
  api.onNewVersion((...args) => calls.push(args))
  stop()
  ipcRenderer.emit('erp:new-version', { sender: ipcRenderer })
  api.onNewVersion(() => calls.push('晚登记'))
  assert.deepEqual(calls, [[], '晚登记'])
})

test('ERP 子窗口保留新版提示，不接管主窗口的消息轮询', () => {
  const { world } = load(origin, true, false)
  assert.deepEqual(Object.keys(world.erpDesktop).sort(), ['onNewVersion', 'version'])
})

test('回调不泄露事件，注销后不积累监听；不可序列化的错误参数不发 IPC', () => {
  const { world: { erpDesktop: api }, sent, ipcRenderer } = load(origin)
  const calls = []
  const off = [
    api.onHeartbeat((...args) => calls.push(args)),
    api.onNoticeClick((...args) => calls.push(args)),
    api.onRobotClick((...args) => calls.push(args))
  ]
  function emit() {
    ipcRenderer.emit('erp:heartbeat', {}, 'other')
    ipcRenderer.emit('erp:notice-click', {}, 'key', 'other')
    ipcRenderer.emit('erp:robot-click', {}, 'other')
  }
  emit()
  off.forEach(stop => stop())
  emit()
  assert.deepEqual(calls, [[], ['key'], []])
  api.notify({ key: 'a', text() {} })
  api.setRobot({ face: 'idle', count: {} })
  api.notify({ key: 'a', text: '更新', body: '正文' })
  api.setRobot({ face: 'idle', count: 20, body: '正文' })
  api.setRobot(null)
  assert.deepEqual(JSON.parse(JSON.stringify(sent.slice(1))), [
    ['erp:notify', { key: 'a', text: '更新' }],
    ['erp:robot', { face: 'idle', count: 20 }],
    ['erp:robot', null]
  ])
})
