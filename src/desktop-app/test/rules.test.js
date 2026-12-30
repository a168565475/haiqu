'use strict'

const test = require('node:test')
const assert = require('node:assert/strict')
const {
  parseErpUrl, isErpUrl, navigationFor, canOpenChild, trustedFrame,
  windowBounds, exitController, shortcutFor, nextZoom
} = require('../dist-js/rules')

const origin = 'https://erp.example.com'

test('配置只取站点，保留非默认端口，允许两种本机地址', () => {
  assert.equal(parseErpUrl('https://ERP.example.com:443/abc?r=1#here'), origin)
  assert.equal(parseErpUrl('https://erp.example.com:8443/'), origin + ':8443')
  assert.equal(parseErpUrl('http://127.0.0.1:8080/login'), 'http://127.0.0.1:8080')
  assert.equal(parseErpUrl('http://localhost'), 'http://localhost')
})

test('不接受不安全的配置、凭据或本机地址的变形', () => {
  for (const value of [
    '', '无效', null, 'http://outside.example', 'http://localhost.evil.com', 'http://127.0.0.1@evil.com',
    'http://127.1', 'http://[::1]', 'http://2130706433', 'https://user:pwd@erp.example.com',
    'file:///a', 'javascript:void(0)', 'data:text/plain,x', 'blob:' + origin + '/x', 'https:erp.example.com'
  ]) assert.throws(() => parseErpUrl(value), /ERP_URL/)
})

test('只有 ERP 自己的网页可用 ERP 接口，扫码站也不行', () => {
  assert.equal(isErpUrl(origin + '/login?a=1', origin), true)
  assert.equal(isErpUrl('http://127.0.0.1:8080', 'http://127.0.0.1:8080'), true)
  for (const url of [
    origin + '.evil.com', origin + '@evil.com', origin + ':8443', 'https://user@erp.example.com',
    'http://erp.example.com', 'blob:' + origin + '/a', 'https://open.work.weixin.qq.com/', 'bad'
  ]) assert.equal(isErpUrl(url, origin), false)
})

test('ERP 和两个企业微信扫码地址允许顶层跳转', () => {
  assert.equal(navigationFor(origin + '/callback', origin), 'stay')
  assert.equal(navigationFor('http://localhost:8080/login', 'http://localhost:8080'), 'stay')
  for (const host of ['login.work.weixin.qq.com', 'open.work.weixin.qq.com']) {
    assert.equal(navigationFor('https://' + host + '/qr?a=b', origin), 'stay')
    assert.equal(navigationFor('https://' + host + '.evil.com/', origin), 'external')
    assert.equal(navigationFor('https://' + host + ':444/', origin), 'external')
  }
})

test('外部 HTTPS 和企业微信客户端交给系统，其他协议和坏地址拒绝', () => {
  for (const url of ['https://other.example', origin + '.evil.com', origin + '@evil.com', 'wxwork://open']) {
    assert.equal(navigationFor(url, origin), 'external')
  }
  for (const url of ['http://other.example', 'http://login.work.weixin.qq.com/', 'file:///a',
    'javascript:alert(1)', 'data:text/html,x', 'blob:' + origin + '/a', 'bad', null]) {
    assert.equal(navigationFor(url, origin), 'deny')
  }
})

test('新窗口只收 ERP 或 ERP 页面自己的 blob', () => {
  assert.equal(canOpenChild(origin + '/a', origin, origin), true)
  assert.equal(canOpenChild('blob:' + origin + '/id', origin + '/a', origin), true)
  assert.equal(canOpenChild('blob:' + origin + '.other/id', origin, origin), false)
  assert.equal(canOpenChild('blob:' + origin + '/id', 'https://open.work.weixin.qq.com', origin), false)
  assert.equal(canOpenChild('https://login.work.weixin.qq.com', origin, origin), false)
  assert.equal(canOpenChild('about:blank', origin, origin), false)
})

test('IPC 必须同时匹配指定窗口、当前顶层帧和页面，不接 iframe、旧帧或别的小窗', () => {
  const file = origin + '/login'
  const frame = { url: file }
  const sender = { mainFrame: frame }
  const accepts = (source, member) => trustedFrame({ sender: source, senderFrame: member }, sender, url => isErpUrl(url, origin))
  assert.equal(accepts(sender, frame), true)
  assert.equal(accepts(sender, { url: file }), false)
  assert.equal(accepts({ mainFrame: frame }, frame), false)
  assert.equal(accepts(sender, null), false)
  frame.url = 'https://login.work.weixin.qq.com/'
  assert.equal(accepts(sender, frame), false)
})

const primary = { x: 0, y: 0, width: 1920, height: 1080 }
const left = { x: -1920, y: 0, width: 1920, height: 1080 }
const saved = { x: -1830, y: 50, width: 1280, height: 800 }

test('没存过位置用主屏默认值，副屏在左边也能还原', () => {
  assert.equal(windowBounds(undefined, [primary]), null)
  assert.deepEqual(windowBounds(saved, [primary, left]), saved)
  assert.deepEqual(windowBounds(primary, [primary]), primary)
})

test('拔掉副屏或只剩一点边角可见时回主屏', () => {
  assert.equal(windowBounds(saved, [primary]), null)
  assert.equal(windowBounds({ ...saved, x: -1279 }, [primary]), null)
  assert.equal(windowBounds({ ...saved, x: 30, y: -700 }, [primary]), null)
})

test('损坏的位置和尺寸不会交给窗口', () => {
  for (const bad of [null, [], {}, 'bad', { ...primary, x: '0' }, { ...primary, y: NaN },
    { ...primary, width: 0 }, { ...primary, height: -1 }, { ...primary, width: 2 ** 32 }]) {
    assert.equal(windowBounds(bad, [primary]), null)
  }
})

test('主窗口退出时选择留下，下一次点击关闭仍收进托盘，可以再次退出', () => {
  const exit = exitController()
  assert.equal(exit.hideOnClose(), true)
  assert.equal(exit.request(undefined), 'quit')
  assert.equal(exit.hideOnClose(), false)
  exit.stay()
  assert.equal(exit.hideOnClose(), true)
  assert.equal(exit.request(undefined), 'quit')
})

test('先逐个关闭子窗口，留下时停止退出，不会关掉主窗口', () => {
  const exit = exitController()
  assert.equal(exit.request(4), 'close-child')
  assert.equal(exit.request(4), 'wait')
  assert.equal(exit.childClosed(7), false)
  exit.stay()
  assert.equal(exit.childClosed(4), false)
  assert.equal(exit.hideOnClose(), true)
  assert.equal(exit.request(5), 'close-child')
  assert.equal(exit.childClosed(5), true)
  assert.equal(exit.request(undefined), 'quit')
})

test('系统结束会话不拦关机，也不收进托盘', () => {
  const exit = exitController()
  assert.equal(exit.endingSession, false)
  exit.endSession()
  assert.equal(exit.endingSession, true)
  assert.equal(exit.hideOnClose(), false)
})

test('F5 和 Ctrl+R 刷新，数字键盘也能缩放，普通输入不拦截', () => {
  const key = { type: 'keyDown', key: 'r', control: true }
  assert.equal(shortcutFor(key), 'refresh')
  assert.equal(shortcutFor({ ...key, control: false, key: 'F5' }), 'refresh')
  for (const char of ['=', '+']) assert.equal(shortcutFor({ ...key, key: char }), 'in')
  assert.equal(shortcutFor({ ...key, key: '-' }), 'out')
  assert.equal(shortcutFor({ ...key, key: '0' }), 'reset')
  for (const change of [{ control: false }, { type: 'keyUp' }, { alt: true }, { key: 'p' }]) {
    assert.equal(shortcutFor({ ...key, ...change }), null)
  }
  assert.equal(nextZoom(1.2, 'reset'), 1)
  assert.equal(nextZoom(1.2, 'out'), 1.1)
  assert.equal(nextZoom(1.1, 'in'), 1.2)
})
