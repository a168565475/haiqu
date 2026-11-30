const assert = require('node:assert/strict')
const { chromium } = require('../src/frontend/node_modules/playwright-core')
const base = process.env.WORKBENCH_TEST_URL || 'http://localhost:8080'
const card = new URL('/wecom/workbench', base).href
const ua = 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Mobile Safari/537.36 wxwork/4.1'

async function run() {
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true })
  try {
    const page = await browser.newPage({ viewport: { width: 360, height: 171 }, userAgent: ua })
    let uid = 1, role = 'PURCHASING', permission = 'v1', requests = 0, loginReads = 0, clock = 0, details = 0
    await page.addInitScript(() => { const now = Date.now.bind(Date); window.cardOffset = 0; Date.now = () => now() + window.cardOffset })
    await page.route(url => url.pathname.startsWith('/api/'), async route => {
      const u = new URL(route.request().url())
      assert.equal(route.request().method(), 'GET', 'browser uses read-only fixture requests')
      let body
      if (u.pathname === '/api/auth/me/') {
        loginReads++
        body = { authenticated: true, user: { id: uid, username: 'test'+uid, display_name: '测试', is_superuser: false, data_scope: 'SELF',
          employee: { id: 'e'+uid, employee_code: 'E'+uid, display_name: '测试', status: 'ACTIVE', primary_department_code: role === 'PURCHASING' ? 'DEPT_PURCHASE' : 'DEPT_FINANCE' },
          permissions: role === 'FINANCE' && permission !== 'receipts' ? ['finance.view_purchasepayable'] : [], effective_access: { active: true, is_superuser: false, roles: [{ id: 'r', code: role, name: role }], actions: {}, legacy_sources: [], version: permission } } }
      } else if (u.pathname.endsWith('/purchase-tracking/workbench/')) {
        requests++; body = { data: { counts: { shortage: requests, due_today: 2, overdue: 0 } } }
      } else if (u.pathname.endsWith('/purchase-tracking/workbench-items/')) {
        assert.equal(u.searchParams.get('category'), 'shortage'); details++
        body = { data: [{ task_number: 'SC-TEST', material_name: '测试物料', specification: '' }], meta: { page:1,total:1,total_pages:1,page_size:20 } }
      } else if (u.pathname.endsWith('/finance/purchase-payables/')) {
        body = { data: [], meta: { page: 1, page_size:1,total:8,total_pages:8 } }
      } else if (u.pathname.endsWith('/finance/statements/')) {
        assert.equal(u.searchParams.get('status'), 'ACTIVE')
        body = { data: [], meta: { page: 1, page_size:1,total:4,total_pages:4 } }
      } else { return route.fulfill({ json: { data: [], count: 0, unread_count: 0 } }) }
      await route.fulfill({ json: body })
    })
    const value = () => page.locator('.role-card .metrics strong').first()
    async function expectCount(n) {
      try { await page.waitForFunction(n => document.querySelector('.role-card .metrics strong')?.textContent === String(n), n, { timeout: 12000 }) }
      catch (error) { throw new Error(`Expected ${n}, got ${await page.locator('body').innerText()}; ${requests} summary and ${loginReads} identity requests; path ${new URL(page.url()).pathname}`, { cause: error }) }
    }
    await page.goto(card); await expectCount(1)
    assert.equal(await page.locator('.role-card').evaluate(el => el.offsetHeight),171)
    const href = await value().locator('..').getAttribute('href')
    assert.equal(new URL(href).protocol,'wxwork:')
    await page.goto(card); await expectCount(1); assert.equal(requests,1)
    async function resume(offset) {
      const before = loginReads
      await page.evaluate(offset => { window.cardOffset=offset; document.dispatchEvent(new Event('visibilitychange')) }, offset)
      await page.waitForFunction(() => !!document.querySelector('.role-card .metrics'))
      assert.ok(loginReads > before)
    }
    await resume(29*60000);assert.equal(requests,1)
    clock = 30*60000+2000;await resume(clock);await expectCount(2)
    permission='v2'; await resume(clock);await expectCount(3)
    const link = new URL(href).searchParams.get('url')
    await page.goto(link);await page.getByText('SC-TEST').waitFor();assert.equal(details,1)
    await page.reload();await page.getByText('SC-TEST').waitFor();assert.equal(details,2)
    uid=2;role='FINANCE';await page.goto(card);await expectCount(8)
    await page.getByRole('heading',{name:'财务待办'}).waitFor()
    assert.equal(await page.getByText('待采购物料').count(),0)
    assert.equal(await page.locator('.role-card').evaluate(el => el.scrollWidth<=el.clientWidth),true)
    permission='receipts';await resume(0);await expectCount(4)
    await page.getByText('未核销对账单').waitFor()
    assert.equal(await page.getByText('待补价格').count(),0)
    console.log('PASS: 360px role card, ordinary reopen, 29/30 minutes, changed permission, fresh drill and replacement account.')
  } finally { await browser.close() }
}
run().catch(e => { console.error(e.message);process.exitCode=1 })
