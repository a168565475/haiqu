'use strict'

const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const { openSettings } = require('../dist-js/settings')

test('坏文件或写不进去仍能用，当前会话的调整不会丢', t => {
  t.mock.method(fs, 'readFileSync', () => '{')
  t.mock.method(fs, 'writeFileSync', () => { throw new Error('只读') })
  const settings = openSettings('settings.json')
  assert.equal(settings.value.zoom, 1)
  settings.save({ zoom: 1.3 })
  assert.equal(settings.value.zoom, 1.3)
})

test('设置按字段读取，旧窗口还原时保留其他选择', t => {
  let saved = '{"zoom":0,"maximized":"false","trayHintShown":true,"autoStartInitialized":true}'
  t.mock.method(fs, 'readFileSync', () => saved)
  t.mock.method(fs, 'writeFileSync', (_, data) => { saved = data })
  const settings = openSettings('settings.json')
  assert.equal(settings.value.zoom, 1)
  assert.equal(settings.value.showRobot, true)
  assert.equal(settings.value.maximized, false)
  settings.save({ zoom: 1.2, maximized: true, showRobot: false, robotPosition: { x: -240, y: 3 } })
  const reopened = openSettings('settings.json').value
  assert.equal(reopened.zoom, 1.2)
  assert.equal(reopened.maximized, true)
  assert.equal(reopened.trayHintShown, true)
  assert.equal(reopened.autoStartInitialized, true)
  assert.equal(reopened.showRobot, false)
  assert.deepEqual(reopened.robotPosition, { x: -240, y: 3 })
})
