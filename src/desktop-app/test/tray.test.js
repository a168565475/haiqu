'use strict'

const test = require('node:test')
const assert = require('node:assert/strict')
const { autoStartAction, trayIconFor, canRegister } = require('../dist-js/rules')

const empty = { openAtLogin: false, executableWillLaunchAtLogin: false, launchItems: [] }

test('只在首次运行且没有系统登记时默认打开开机启动', () => {
  assert.equal(autoStartAction({}, empty), 'enable')
  assert.equal(autoStartAction({}, { ...empty, openAtLogin: true }), 'none')
  assert.equal(autoStartAction({}, { ...empty, executableWillLaunchAtLogin: true }), 'none')
})

test('在菜单关过，重启或更新后不重新登记', () => {
  assert.equal(autoStartAction({ autoStartInitialized: true }, empty), 'none')
})

test('任务管理器禁用后，即使丢了设置文件也不重新登记', () => {
  const disabled = { ...empty, launchItems: [{ enabled: false, args: ['--hidden'] }] }
  assert.equal(autoStartAction({}, disabled), 'none')
  assert.equal(autoStartAction({ autoStartInitialized: true }, disabled), 'none')
})

test('仅正式 Windows 包登记，开发、未打包和本机地址都不登记', () => {
  const origin = 'https://erp.example.com'
  assert.equal(canRegister('win32', true, origin), true)
  assert.equal(canRegister('win32', false, origin), false)
  assert.equal(canRegister('darwin', true, origin), false)
  assert.equal(canRegister('win32', true, 'http://127.0.0.1:8080'), false)
  assert.equal(canRegister('win32', true, 'https://localhost'), false)
})

test('托盘跟随任务栏深浅，即使应用配色相反也选对', () => {
  const state = { scaleFactor: 1, appDark: true, systemDark: false }
  assert.equal(trayIconFor(state), 'tray-light-16.png')
  assert.equal(trayIconFor({ ...state, appDark: false, systemDark: true }), 'tray-dark-16.png')
  assert.equal(trayIconFor({ ...state, systemDark: undefined }), 'tray-dark-16.png')
})

test('托盘按屏幕缩放选原图，介于两档时用较大的现成图', () => {
  for (const [scaleFactor, pixels] of [[1, 16], [1.25, 20], [1.5, 24], [1.75, 32], [2, 32], [2.5, 32]]) {
    assert.equal(trayIconFor({ scaleFactor, systemDark: false }), 'tray-light-' + pixels + '.png')
    assert.equal(trayIconFor({ scaleFactor, systemDark: true }), 'tray-dark-' + pixels + '.png')
  }
})
