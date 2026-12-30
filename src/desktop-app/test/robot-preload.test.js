'use strict'

const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const { runInNewContext } = require('node:vm')
const { EventEmitter } = require('node:events')

function load(t, reduced = false) {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const ipc = new EventEmitter()
  const sent = []
  ipc.send = (...args) => sent.push(args)
  const events = new EventEmitter()
  const element = () => {
    const el = new EventEmitter()
    el.addEventListener = el.on.bind(el)
    return el
  }
  const image = element()
  const badge = element()
  const root = element()
  root.setPointerCapture = id => { root.captured = id }
  const motion = element()
  motion.matches = reduced
  const file = 'dist-js/robot-preload.js'
  assert.ok(fs.existsSync(file), '机器人尚未接收状态')
  runInNewContext(fs.readFileSync(file, 'utf8'), {
    require(name) {
      assert.equal(name, 'electron')
      return { ipcRenderer: ipc }
    },
    process: { isMainFrame: true }, location: { protocol: 'file:' },
    window: { addEventListener: events.on.bind(events), matchMedia: () => motion },
    document: { querySelector: key => ({ img: image, span: badge, '#robot': root })[key] },
    setTimeout, clearTimeout
  })
  events.emit('DOMContentLoaded')
  const draw = (face, count, animate) => ipc.emit('robot:state', {}, face ? { face, count } : null, animate)
  return { image, badge, root, motion, draw, sent }
}

test('角标上限 999+，新消息和回答各放一个周期，中途只变数字不打断动画', t => {
  const { image, badge, root, draw } = load(t)
  draw('idle', 0)
  assert.equal(badge.textContent, '')
  assert.equal(image.src, 'idle.webp')
  for (const [face, length] of [['unread', 10200], ['answered', 3000]]) {
    draw(face, 1000, true)
    const live = image.src
    assert.ok(live.startsWith('live/' + face + '.webp'))
    assert.equal(badge.textContent, '999+')
    image.onload()
    t.mock.timers.tick(length - 1)
    draw(face, 999, false)
    assert.equal(badge.textContent, '999')
    assert.equal(image.src, live)
    t.mock.timers.tick(1)
    assert.equal(image.src, face + '.webp')
  }
  draw(null)
  assert.equal(root.hidden, true)
  assert.equal(badge.textContent, '')
})

test('减少动画时不播放，中途切换也立即停；右键不触发左键拖动', t => {
  const { image, draw, motion, sent, root } = load(t, true)
  draw('unread', 1, true)
  assert.equal(image.src, 'unread.webp')
  motion.matches = false
  motion.emit('change')
  draw('answered', 0, true)
  assert.match(image.src, /^live\//)
  motion.matches = true
  motion.emit('change')
  assert.equal(image.src, 'answered.webp')
  root.emit('pointerdown', { button: 2, pointerId: 2 })
  root.emit('pointerup', { pointerId: 2 })
  root.emit('pointerdown', { button: 0, pointerId: 7 })
  root.emit('pointermove', { pointerId: 1 })
  root.emit('pointermove', { pointerId: 7 })
  root.emit('pointerup', { pointerId: 7 })
  root.emit('lostpointercapture', { pointerId: 7 })
  assert.deepEqual(sent, [['robot:pointer', 'down'], ['robot:pointer', 'move'], ['robot:pointer', 'up']])
})
