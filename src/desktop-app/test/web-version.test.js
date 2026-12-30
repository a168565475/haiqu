'use strict'

const test = require('node:test')
const assert = require('node:assert/strict')
const { createHash } = require('node:crypto')
const { setImmediate: flush } = require('node:timers/promises')
const { versionChanged } = require('../dist-js/rules')
const { indexVersion, webVersions } = require('../dist-js/web-version')

const origin = 'https://erp.example.com'
const page = name => '<div id="app"></div><script src="' + name + '.js"></script>'
const html = (body, status = 200, type = 'text/html; charset=utf-8') =>
  new Response(body, { status, headers: { 'Content-Type': type, ETag: 'always-the-same' } })

test('只有两个值都有效且不相同时才算变动', () => {
  assert.equal(versionChanged('a', 'b'), true)
  for (const [first, latest] of [['a', 'a'], [null, 'a'], ['a', null], ['', 'a'], ['a', '']]) {
    assert.equal(versionChanged(first, latest), false)
  }
})

test('只取不带 Cookie 的 index.html，按正文 SHA-256 判断，忽略相同的 ETag', async t => {
  const requests = []
  const contents = [page('one'), page('two')]
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    requests.push({ url, options })
    return html(contents.shift())
  })
  const first = await indexVersion(origin)
  assert.equal(first, createHash('sha256').update(page('one')).digest('hex'))
  assert.equal(versionChanged(first, await indexVersion(origin)), true)
  for (const { url, options } of requests) {
    assert.equal(url, origin + '/index.html')
    assert.equal(options.credentials, 'omit')
    assert.equal(options.cache, 'no-store')
    assert.equal(options.redirect, 'error')
  }
})

test('网络失败、非 200、非 HTML、缺 app 的维护页均无标记', async t => {
  const answers = [html(page('a'), 503), html(page('b'), 404), html(page('a'), 200, 'text/plain'),
    html('<h1>维护中</h1>'), html('<div id="application"></div>')]
  t.mock.method(globalThis, 'fetch', async () => {
    if (answers.length) return answers.shift()
    throw new Error('offline')
  })
  for (let i = 0; i < 6; i++) assert.equal(await indexVersion(origin), null)
})

const tenMinutes = 600_000
function monitor(t, results) {
  t.mock.timers.enable({ apis: ['setTimeout', 'setInterval'] })
  const requests = []
  t.mock.method(globalThis, 'fetch', async () => {
    const result = results.shift()
    requests.push(result)
    return result ? html(page(result)) : html('维护中')
  })
  const watch = webVersions(origin)
  const tick = async ms => {
    t.mock.timers.tick(ms)
    await flush()
  }
  return { watch, tick, requests }
}

test('满十分钟才查，间隔三十秒的第二次取值相同才通知，通知一次', async t => {
  const { watch, tick, requests } = monitor(t, ['a', 'b', 'b'])
  let calls = 0
  const stop = watch(() => calls++)
  await tick(tenMinutes - 1)
  assert.equal(requests.length, 1)
  await tick(1)
  assert.equal(requests.length, 2)
  await tick(29999)
  assert.equal(calls, 0)
  await tick(1)
  assert.equal(calls, 1)
  await tick(tenMinutes)
  assert.equal(calls, 1)
  stop()
})

test('部署途中有维护页、回滚或连续两个不同版本时不提示，再稳定后才提示', async t => {
  const { watch, tick } = monitor(t, ['a', null, 'b', null, 'b', 'a', 'b', 'c', 'c', 'c'])
  let calls = 0
  const stop = watch(() => calls++)
  await flush()
  await tick(tenMinutes)
  for (let round = 0; round < 4; round++) {
    await tick(tenMinutes)
    assert.equal(calls, 0)
    await tick(30000)
    assert.equal(calls, round === 3 ? 1 : 0)
  }
  stop()
})

test('重载时放弃旧页还没确认的变动，新页重新记，其他窗口继续检查', async t => {
  const { watch, tick, requests } = monitor(t, ['a', 'a', 'b', 'b', 'b', 'b'])
  const calls = []
  const stop = watch(() => calls.push('旧主窗口'))
  const stopChild = watch(() => calls.push('子窗口'))
  await flush()
  await tick(tenMinutes)
  assert.equal(requests.length, 3)
  stop()
  const stopNew = watch(() => calls.push('刷新后'))
  await flush()
  await tick(30000)
  await tick(tenMinutes)
  assert.deepEqual(calls, ['子窗口'])
  stopChild()
  stopNew()
  await tick(tenMinutes)
  assert.equal(requests.length, 6)
})

test('第一次取不到首页时，下一次有效值只当基准', async t => {
  const { watch, tick, requests } = monitor(t, [null, 'a', 'b', 'b'])
  let calls = 0
  const stop = watch(() => calls++)
  await flush()
  await tick(tenMinutes)
  await tick(30000)
  assert.equal(requests.length, 2)
  assert.equal(calls, 0)
  await tick(tenMinutes)
  await tick(30000)
  assert.equal(calls, 1)
  stop()
})
