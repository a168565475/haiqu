const assert = require('node:assert/strict')
const { chromium } = require('../src/frontend/node_modules/playwright-core')

const url = process.env.WAREHOUSE_CARD_URL || 'http://localhost:8080/wecom/workbench/warehouse'
const phone = { viewport: { width: 360, height: 171 } }
const wecom = 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Mobile Safari/537.36 wxwork/4.1'

async function checkFirstPaint(browser) {
  const page = await browser.newPage(phone)
  let release
  const held = new Promise(resolve => { release = resolve })
  await page.route('**/*', async route => {
    if (['script', 'stylesheet'].includes(route.request().resourceType())) {
      await held
      return route.abort('failed')
    }
    return route.continue()
  })
  try {
    await page.goto(url, { waitUntil: 'commit' })
    await page.getByRole('heading', { name: '仓库待办' }).waitFor()
    const shell = page.locator('#warehouse-start')
    assert.equal(await shell.getByRole('status').innerText(), '正在连接海趣 ERP…')
    assert.equal(await shell.getByRole('button').isVisible(), false)
    assert.equal(await shell.evaluate(el => el.getBoundingClientRect().height), 171)
    await page.waitForFunction(() => performance.getEntriesByName('first-contentful-paint').length > 0)
    await shell.getByRole('button', { name: '重新加载' }).waitFor({ timeout: 8000 })
    assert.equal(await shell.getByRole('status').innerText(), '连接较慢，可以继续等待。')
    assert.equal(await page.evaluate(() => document.documentElement.scrollHeight), 171)
  } finally {
    release()
    await page.unrouteAll({ behavior: 'wait' })
    await page.close()
  }
}

async function checkLoginRetry(browser) {
  const page = await browser.newPage({ ...phone, userAgent: wecom })
  let offline = true
  let release
  const held = new Promise(resolve => { release = resolve })
  let attempted = 0
  await page.route('**/api/auth/me/', async route => {
    attempted++
    if (!offline) return route.continue()
    await held
    return route.abort('timedout')
  })
  await page.route('**/api/auth/wecom/start/**', route => route.abort())
  try {
    const checking = page.waitForRequest(request => new URL(request.url()).pathname === '/api/auth/me/')
    await page.goto(url, { waitUntil: 'commit' })
    await checking
    const shell = page.locator('#warehouse-start')
    assert.equal(await shell.isVisible(), true)
    release()
    await shell.getByText('仓库待办加载失败，请检查网络。').waitFor()
    offline = false
    const login = page.waitForRequest(request => new URL(request.url()).pathname === '/api/auth/wecom/start/')
    await shell.getByRole('button', { name: '重新加载' }).click()
    assert.equal(new URL((await login).url()).searchParams.get('next'), new URL(url).pathname)
    assert.equal(attempted, 2)
  } finally {
    release()
    await page.close()
  }
}

async function run() {
  const browser = await chromium.launch({
    executablePath: process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    headless: true,
  })
  try {
    await checkFirstPaint(browser)
    await checkLoginRetry(browser)
    // 只使用真实的匿名会话。普通浏览器应呈现原登录页并移除卡片占位。
    const page = await browser.newPage(phone)
    await page.goto(url, { waitUntil: 'domcontentloaded' })
    await page.waitForURL(target => target.pathname === '/login' && target.searchParams.get('redirect') === new URL(url).pathname)
    await page.locator('#warehouse-start').waitFor({ state: 'detached' })
    console.log('PASS: first paint before scripts and CSS, slow indicator, session failure, reload, WeCom return path and ordinary login.')
  } finally {
    await browser.close()
  }
}

run().catch(error => { console.error(error.message); process.exitCode = 1 })
