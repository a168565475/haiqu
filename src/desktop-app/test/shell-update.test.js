'use strict'

const assert = require('node:assert/strict')
const test = require('node:test')
const { EventEmitter } = require('node:events')
const { setImmediate: flush } = require('node:timers/promises')
const fs = require('node:fs')
const { scheduleChecks, updateLog } = require('../dist-js/shell-update')

test('首次检查有随机延时，每隔一天再查，下载失败后仍可继续', async t => {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval'] })
  t.mock.method(Math, 'random', () => 0.5)
  const updater = new EventEmitter()
  let checks = 0
  const failures = []
  updater.checkForUpdates = async () => {
    checks++
    if (checks === 1) throw new Error('404')
    if (checks === 2) return { downloadPromise: Promise.reject(new Error('下载中断')) }
    return { downloadPromise: null }
  }
  const stop = scheduleChecks(updater, error => failures.push(error.message))
  assert.equal(updater.autoInstallOnAppQuit, true)
  assert.equal(updater.autoRunAppAfterInstall, false)
  assert.equal(updater.autoDownload, true)
  t.mock.timers.tick(3599999)
  assert.equal(checks, 0)
  t.mock.timers.tick(1)
  await flush()
  assert.equal(checks, 1)
  t.mock.timers.tick(86400000)
  await flush()
  assert.equal(checks, 2)
  t.mock.timers.tick(86400000)
  await flush()
  assert.equal(checks, 3)
  updater.emit('error', new Error('校验失败'))
  assert.deepEqual(failures, ['404', '下载中断', '校验失败'])
  stop()
  t.mock.timers.tick(86400000)
  assert.equal(checks, 3)
})

test('更新日志按字节限制在 1 MB 内，不写 URL 参数、散列片段和响应正文', t => {
  const max = 1024 * 1024
  let log = Buffer.alloc(max - 2)
  t.mock.method(fs, 'statSync', () => ({ size: log.length }))
  t.mock.method(fs, 'writeFileSync', (_, line, options) => {
    log = options.flag === 'a' ? Buffer.concat([log, Buffer.from(line)]) : Buffer.from(line)
  })
  const report = updateLog('update.log')
  report(new Error('HTTP 404 https://erp.example.com/desktop/latest.yml?secret=one#two'))
  report(new Error('下载失败 https://erp.example.com/desktop/a.exe#private'))
  report(new Error('读取失败, rawData: <html>secret</html>'))
  report(new Error('更新失败'.repeat(400000)))
  assert.ok(log.length <= max)
  assert.match(log.toString(), /HTTP 404/)
  assert.match(log.toString(), /下载失败/)
  assert.doesNotMatch(log.toString(), /secret|private|<html>/)
})

test('日志不可写时不影响启动或退出', t => {
  t.mock.method(fs, 'statSync', () => { throw new Error('无法访问') })
  assert.doesNotThrow(() => updateLog('update.log')(new Error('断网')))
})
