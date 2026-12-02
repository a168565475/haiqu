/* Exercise only a new local administrator preview, using the actual Vue views and ERP APIs. */
const assert = require('node:assert/strict')
const { execFileSync } = require('node:child_process')
const { chromium } = require('../src/frontend/node_modules/playwright-core')
const [workshop = 'SEWING', device = 'desktop', ...only] = process.argv.slice(2)
assert.ok(['SEWING', 'METAL', 'ASSEMBLY'].includes(workshop))
assert.ok(['desktop', 'mobile'].includes(device))
const python = source => execFileSync('docker', ['compose','exec','-T','backend','python','manage.py','shell','--no-imports','-c', source], {encoding:'utf8',timeout:240000}).trim()
function createPreview() {
  return JSON.parse(python([
    'from rest_framework.test import APIRequestFactory, force_authenticate',
    'from django.contrib.auth import get_user_model',
    'from apps.workshop_reporting.training_views import PreviewTrainingView',
    'from apps.workshop_reporting.training_launch import unsign_grant',
    'from urllib.parse import urlsplit, parse_qs',
    'import json',
    'request=APIRequestFactory().get("/api/workshop-training/preview/", {"native":"1","workshop":"' + workshop + '","device":"' + device + '"},HTTP_HOST="localhost:8080")',
    'force_authenticate(request,user=get_user_model().objects.filter(is_superuser=True,is_active=True).first())',
    'response=PreviewTrainingView.as_view()(request)',
    'assert response.status_code==200',
    'url=response.data["url"]',
    'grant=unsign_grant(parse_qs(urlsplit(url).fragment)["ticket"][0],"entry",120)',
    'assert grant["preview"] and "_preview_" in grant["database"]',
    'print(json.dumps({"url":url,"db":grant["database"]}))',
  ].join('\n')))
}
const sleep = ms => new Promise(resolve => setTimeout(resolve,ms))
let pricedPipes = []
async function beginLesson(tab, expectedId) {
  const intro = tab.locator('dialog#hq-coach-intro:modal')
  await intro.waitFor({timeout: 75000})
  const lesson = await tab.evaluate(() => JSON.parse(sessionStorage.getItem('hq-real-tour-' + window.__HQ_TRAINING__.nonce)))
  assert.equal(lesson.id, expectedId)
  const title = expectedId==='cutting-receipt' && !lesson.i ? '裁剪报工' : lesson.title
  assert.equal(await intro.locator('h2').innerText(), title)
  assert.ok((await intro.locator('.intro-purpose').innerText()).trim())
  assert.ok((await intro.locator('.intro-task').innerText()).trim())
  assert.equal(await tab.locator('[data-hq-focus="true"]').count(), 0, '点击开始前应停在开场说明')
  if (!lesson.i && lesson.previousResult) assert.equal(await intro.locator('.intro-result').innerText(),lesson.previousResult)
  const start = intro.getByRole('button', {name:'下一步，开始练习', exact:true})
  assert.ok(await start.evaluate(el => {
    const r = el.getBoundingClientRect(), title = el.closest('dialog').querySelector('h2')
    return parseFloat(getComputedStyle(title).fontSize) >= 28 && r.top >= 0 && r.bottom <= innerHeight &&
      r.left >= 0 && r.right <= innerWidth && el.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2))
  }), '应能在当前视口看清标题、直接点击开始')
  console.log('开始本项练习', await intro.innerText())
  await start.click()
  await intro.waitFor({state:'hidden'})
  await tab.locator('[data-hq-focus="true"]').first().waitFor({timeout:30000})
}
async function checkPointer(tab, selector) {
  await tab.waitForFunction(selector => {
    const hand = document.querySelector('#hq-coach-pointer[data-side]')
    if (!hand || getComputedStyle(hand).visibility !== 'visible' || getComputedStyle(hand).pointerEvents !== 'none') return false
    const r = hand.getBoundingClientRect()
    const tipX = hand.dataset.side === 'right' ? r.left : r.right
    const tipY = r.top + r.height / 2
    return [...document.querySelectorAll(selector)].some(el => {
      const box = el.getBoundingClientRect()
      return box.width && box.height && tipX >= box.left - 2 && tipX <= box.right + 2 &&
        tipY >= box.top - 2 && tipY <= box.bottom + 2
    })
  }, selector, {timeout: 5000})
}
async function checkCoachLayout(tab) {
  await tab.waitForFunction(() => document.querySelector('#hq-coach .coach-why')?.innerText.trim() &&
    document.querySelector('[data-hq-focus="true"]'))
  const measure = () => tab.evaluate(() => {
    const card = document.querySelector('#hq-coach')
    const el = document.querySelector('[data-hq-focus="true"]')
    if (!el) return null
    const rect = card.getBoundingClientRect(), target = el.getBoundingClientRect()
    const items = ['h2', '.coach-progress', 'strong', '.coach-why'].map(s => card.querySelector(s))
    const covered = rect.left < target.right && rect.right > target.left && rect.top < target.bottom && rect.bottom > target.top
    const center = document.elementFromPoint(target.left + target.width / 2, target.top + target.height / 2)
    const insideCard = n => {
      const bounds = n.getBoundingClientRect()
      return bounds.top >= rect.top && bounds.bottom <= rect.bottom && bounds.left >= rect.left && bounds.right <= rect.right
    }
    const visibleTogether = items.every(insideCard)
    const oldScroll = card.scrollTop
    if (!visibleTogether) card.scrollTop += items[3].getBoundingClientRect().bottom - rect.bottom + 4
    const whyReachable = insideCard(items[3])
    card.scrollTop = oldScroll
    return {
      viewport: [innerWidth, innerHeight], box: [rect.width, rect.height].map(Math.round),
      title: items[0].innerText, progress: items[1].innerText, hint: items[2].innerText, why: items[3].innerText,
      fonts: [items[0], items[2], items[3]].map(n => parseFloat(getComputedStyle(n).fontSize)),
      readable: items.every(n => n.innerText.trim() && n.getBoundingClientRect().height && n.getBoundingClientRect().width),
      visibleTogether, whyReachable,
      onScreen: rect.top >= -1 && rect.left >= -1 && rect.bottom <= innerHeight + 1 && rect.right <= innerWidth + 1,
      targetClickable: el.contains(center), covered,
      targetRect: [target.x, target.y, target.width, target.height].map(Math.round),
      hit: center && [center.tagName, center.className?.toString()].join('.'),
    }
  })
  let layout
  for (let attempt = 0; attempt < 12; attempt++) {
    layout = await measure()
    if (layout?.targetClickable && layout.onScreen && !layout.covered) break
    await sleep(120)
  }
  const details = JSON.stringify(layout)
  assert.ok(layout?.readable && layout.whyReachable && layout.onScreen && layout.targetClickable && !layout.covered, details)
  const minimum = device === 'desktop' ? [24, 20, 16] : [22, 18, 16]
  assert.ok(layout.fonts.every((size, i) => size >= minimum[i]), details)
  assert.match(layout.progress, /\d+\s*\/\s*\d+/, details)
  assert.notEqual(layout.why, layout.hint)
  console.log('引导框', details)
}
async function checkSpotlight(tab) {
  const focus = tab.locator('[data-hq-focus="true"]')
  await checkPointer(tab, '[data-hq-focus="true"]')
  const hand = tab.locator('#hq-coach-pointer span')
  assert.ok(await hand.evaluate(el => el.getAnimations().some(animation => animation.playState === 'running')))
  await tab.emulateMedia({reducedMotion: 'reduce'})
  assert.equal(await hand.evaluate(el => el.getAnimations().length), 0)
  await tab.emulateMedia({reducedMotion: 'no-preference'})
  const instruction = await tab.locator('#hq-coach strong').innerText()
  const covered = await (await tab.waitForFunction(() => {
    const mask = document.querySelector('#hq-coach-mask')
    for (const el of document.querySelectorAll('button:not(:disabled),a[href]')) {
      const r = el.getBoundingClientRect()
      const x = r.left + r.width / 2, y = r.top + r.height / 2
      if (r.width && r.height && document.elementFromPoint(x, y) === mask) return { x, y }
    }
  }, null, { timeout: 25000 })).jsonValue()
  assert.ok(covered, '背景按钮应被遮罩拦住')
  await tab.mouse.click(covered.x, covered.y)
  assert.equal(await tab.locator('#hq-coach strong').innerText(), instruction)
  for (let i = 0; i < 5; i++) {
    await tab.keyboard.press('Tab')
    assert.ok(await tab.evaluate(() => !!document.activeElement.closest('#hq-coach,[data-hq-focus]')), '键盘焦点离开了引导')
  }
  assert.ok(await focus.evaluate(el => {
    const r = el.getBoundingClientRect()
    return el.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2))
  }), '当前按钮应当能直接点到')
}
async function pickDesktopMetalOperations(tab) {
  const pipes = tab.locator('.wr-metal-operation-pipe')
  await checkPointer(tab, '.wr-metal-operation-pipe button:not(:disabled)')
  assert.ok(await pipes.count() >= 2, '练习应包含多支管件')
  const operations = pipe => pipe.locator('button:not(:disabled)').filter({ hasNotText: '割管' })
  const first = operations(pipes.nth(0)).first(), second = operations(pipes.nth(1)).nth(1)
  const cancelled = operations(pipes.nth(0)).nth(1)
  assert.ok(await tab.locator('[data-hq-focus="true"]').isDisabled(), '未选择任何组合时不能生成明细')
  const progress = tab.locator('#hq-coach .coach-progress'), step = await progress.innerText()
  for (const button of [first, cancelled, second]) await button.click({ timeout: 8000 })
  assert.equal(await pipes.nth(0).locator('[aria-pressed="true"]').count(), 2, '同一支管可以勾选多道工序')
  assert.equal(await pipes.locator('[aria-pressed="true"]').count(), 3)
  await cancelled.click({ timeout: 8000 })
  assert.equal(await first.getAttribute('aria-pressed'), 'true')
  assert.equal(await second.getAttribute('aria-pressed'), 'true')
  assert.equal(await cancelled.getAttribute('aria-pressed'), 'false')
  assert.equal(await progress.innerText(), step, '勾选及取消操作都应停在本步')
  assert.equal(await pipes.locator('[aria-pressed="true"]').count(), 2)
  pricedPipes = await pipes.filter({has: tab.locator('[aria-pressed="true"]')}).evaluateAll(items => items.map(el => el.dataset.part))
  console.log('两支管件已各选一项', await first.innerText(), await second.innerText())
}

async function pickMobileMetalOption(tab, field, index) {
  await tab.locator('.wage-line-edit [data-field="'+field+'"]').click({ timeout: 8000 })
  const popup = tab.locator('.wage-picker[aria-label="选择'+field+'"]:visible')
  const choices = popup.locator('.wage-picker-option')
  const options = field === '工序' ? choices.filter({ hasNotText: '割管' }) : choices.filter({ hasNotText: '资料待补' })
  const choice = options.nth(index)
  await choice.waitFor({ timeout: 5000 })
  const label = await choice.innerText()
  await choice.click({ timeout: 8000 })
  return label
}

async function fillMetalPrices(tab, layoutOnly) {
  const progress = tab.locator('#hq-coach .coach-progress'), step = await progress.innerText()
  const confirm = tab.locator('[data-hq-focus="true"]')
  if (device === 'desktop') {
    const prices = tab.locator('input[aria-label="申报工价"]:visible')
    assert.equal(await prices.count(), 2, '只应带入两条保留的工序')
    await checkPointer(tab, '.wr-wage-line-table tbody tr:first-child input[aria-label="申报工价"]')
    await tab.locator('[data-testid="choose-metal-operations"]').click({ timeout: 8000 })
    const picker = tab.locator('.el-dialog:has(.wr-metal-operation-pipe):visible')
    await picker.locator('.wr-metal-operation-pipe').first().locator('button:not(:disabled)').first().click({ timeout: 8000 })
    await picker.getByRole('button', { name: '生成明细' }).click({ timeout: 8000 })
    assert.equal(await prices.count(), 3)
    await tab.locator('button[aria-label="删除明细"]:visible').last().click({ timeout: 8000 })
    assert.equal(await prices.count(), 2)
    await confirm.click({ timeout: 8000 })
    await tab.getByText('请补齐工价明细。', { exact: true }).waitFor({ timeout: 5000 })
    assert.equal(await progress.innerText(), step)
    await prices.nth(0).click({ timeout: 8000 })
    if (layoutOnly) return
    await prices.nth(0).fill('0.60')
    await checkPointer(tab, '.wr-wage-line-table tbody tr:nth-child(2) input[aria-label="申报工价"]')
    await prices.nth(1).click({ timeout: 8000 })
    await prices.nth(1).fill('0.80')
  } else {
    const price = tab.locator('.wage-line-edit .wage-price input')
    const chosen = []
    for (const index of [0, 1]) {
      if (index) await tab.locator('.wage-add-row').click({ timeout: 8000 })
      const part = await pickMobileMetalOption(tab, '部位', index)
      const operation = await pickMobileMetalOption(tab, '工序', index)
      chosen.push({ part, operation })
      await checkPointer(tab, '.wage-line-edit .wage-price input')
      if (!index) {
        await confirm.click({ timeout: 8000 })
        await tab.getByText('请填写每次工价', { exact: true }).waitFor({ timeout: 5000 })
        assert.equal(await progress.innerText(), step)
      }
      await price.click({ timeout: 8000 })
      if (!index) {
        const original = tab.viewportSize()
        await tab.setViewportSize({ width: 360, height: 410 })
        await price.scrollIntoViewIfNeeded()
        await price.click({ timeout: 8000 })
        if (layoutOnly) return
        await tab.setViewportSize(original)
      }
      await price.fill(index ? '0.80' : '0.60')
    }
    await tab.locator('.wage-add-row').click({ timeout: 8000 })
    await tab.locator('.wage-line-edit').getByRole('button', { name: '移除' }).click({ timeout: 8000 })
    assert.equal(await tab.locator('.wage-line').count(), 2)
    assert.notEqual(chosen[0].part, chosen[1].part)
    assert.notEqual(chosen[0].operation, chosen[1].operation)
    console.log('手机已选两种组合并移除试加的行', chosen)
  }
  assert.equal(await progress.innerText(), step, '编辑或取消明细都应停在本步')
}

async function mobileIssueQuantity(field) {
  return field.evaluate(el => {
    const details = el.closest('.issue-material')?.textContent || ''
    return details.match(/每根切\s*(\d+)\s*支/)?.[1] || '1'
  })
}

async function course(tab, name, layoutOnly = false) {
  let last = '', stale = 0, missing = 0
  for (let i=0;i<400;i++) {
    await sleep(360)
    const panel=tab.locator('#hq-coach')
    if (!await panel.count()) continue
    const info=await panel.innerText()
    const current=await tab.evaluate(name=>{const ctx=window.__HQ_TRAINING__;if(!ctx)return null
      const state=JSON.parse(sessionStorage.getItem('hq-real-tour-'+ctx.nonce)||'null')
      const step = state?.steps[state.i]
      return {id:state?.id,complete:ctx.completed.includes(name),free:!!step?.freeSelectors,selector:step?.selector,role:ctx.role}
    },name).catch(err=>{if(err.message.includes('Execution context was destroyed'))return null;throw err})
    if(current?.complete){assert.ok(!layoutOnly,'未检查工价输入框');return}
    if(current?.id!==name)continue
    assert.equal(current.role,'director','主管练习中不应切换登录身份')
    if (name==='cutting-receipt' && await tab.locator('#hq-coach-intro:modal').count()) {
      await beginLesson(tab,name)
      continue
    }
    if (last===info) {
      if (++stale>70) throw Error('未能进入下一步：'+info+'；页面：'+(await tab.locator('body').innerText()).slice(-1200))
      continue
    }
    const target=tab.locator('[data-hq-focus="true"]').first()
    if (workshop==='METAL' && name==='issue' && current.free && await tab.locator('.candidate-table:visible').count()) {
      let rows = tab.locator('.candidate-table tr:has([data-can-issue="true"])')
      // 自由选择另一支原管，让入库课实际遇到「已报工的管件没领料」。
      for (const part of pricedPipes) rows = rows.filter({hasNotText: part})
      const select = rows.first().locator('.el-checkbox')
      if (await select.count() && !await tab.locator('.candidate-table .is-checked').count()) await select.click()
      await target.waitFor({ timeout: 6000 })
    }
    if(!await target.count()){
      if(++missing>90)throw Error('找不到目标：'+info+'；页面：'+(await tab.locator('body').innerText()).slice(-1500))
      continue
    }
    missing=0
    const hint=await panel.locator('strong').innerText()
    const targetDesc=await target.evaluate(el=>({tag:el.tagName,type:el.type}))
    if (current.free && workshop === 'METAL' && name === 'wage') {
      assert.match(await panel.locator('.coach-simulation').innerText(), /模拟.*练习副本.*正式/)
      assert.ok(await panel.evaluate(el => el.classList.contains('coach-inline')))
      if (await tab.locator('.wr-metal-operation-pipe:visible').count()) {
        await pickDesktopMetalOperations(tab)
      } else {
        await fillMetalPrices(tab, layoutOnly)
        if (layoutOnly) return
      }
      last = info
      stale = 0
      await target.click({ timeout: 8000 })
      continue
    }
    if (current.free && (workshop === 'METAL' || name === 'issue')) {
      await tab.locator('#hq-coach.coach-inline').waitFor({ timeout: 25000 })
      if (name === 'issue' && await tab.locator('.issue-material-picker:visible').count()) {
        await tab.locator('.issue-material-picker [data-in-stock=true] input').first().check()
      } else if (name === 'issue' && await tab.locator('.request-field input').count()) {
        for (const field of await tab.locator('.request-field input').all()) await field.fill(await mobileIssueQuantity(field))
      } else if (name === 'issue' && await tab.locator('[data-testid="raw-partition"] .quantity-input').count()) {
        for (const field of await tab.locator('[data-testid="raw-partition"] .quantity-input input').all()) await field.fill('1')
      } else if (name === 'assign' && await tab.locator('.assignment-editor .operation input').count()) {
        for (const item of await tab.locator('.assignment-editor .operation input').all()) await item.check()
      } else if (name === 'report') {
        const mobile = await tab.locator('.report-work-page').count()
        const rows = tab.locator(mobile ? '.report-entry' : '.wr-work-report-table tr:has([data-operation])')
        await rows.nth(1).waitFor({ timeout: 25000 })
        assert.equal(await rows.count(), 2, '主管报工应能使用两条批准的自选工价')
        for (const row of await rows.all()) {
          let options
          if (mobile) {
            await row.locator('.report-choice').click()
            options = tab.locator('.report-picker-options:visible .van-cell')
          } else {
            const input = row.locator('[aria-label="选择报工员工"]')
            await row.locator('.el-select__wrapper').click()
            const listId = await input.getAttribute('aria-controls')
            assert.ok(listId, '报工员工选择框应关联本行名单')
            options = tab.locator('[id=' + JSON.stringify(listId) + '] .el-select-dropdown__item')
          }
          await options.filter({ hasText: '金工报工员工丙' }).first().click({ timeout: 8000 })
          await row.locator(mobile ? '.report-quantity input' : 'input[aria-label="本次报工数量"]').fill('2')
        }
      }
      await target.click({ timeout: 8000 })
      if (name === 'report' && await tab.locator('.report-work-page').count()) {
        await tab.locator('.van-dialog__confirm:visible').click({ timeout: 8000 })
      }
      last = info
      stale = 0
      continue
    }
    if (layoutOnly) {
      await checkCoachLayout(tab)
      if (targetDesc.tag === 'INPUT' && hint.includes('元')) {
        if (device === 'mobile') {
          await target.focus()
          await tab.setViewportSize({ width: 360, height: 410 })
          await checkCoachLayout(tab)
        }
        return
      }
    }
    console.log(new URL(tab.url()).pathname, hint)
    last=info;stale=0
    if(await panel.locator('.ack:not([hidden]):visible').count()){
      if((await panel.locator('.ack').innerText())!=='看好了' && (targetDesc.tag==='INPUT' || targetDesc.tag==='TEXTAREA')){
        const value=await target.evaluate(el=>el.matches('.request-field input'))?await mobileIssueQuantity(target)
          :hint.includes('HT26170')?'HT26170':hint.includes('0.60')?'0.60':hint.includes('0.40')?'0.40':hint.match(/(?:填|做了|完成)\s*(\d+)/)?.[1]||'1'
        if (device === 'desktop' && workshop === 'ASSEMBLY' && name === 'report' &&
            await target.getAttribute('aria-label') === '本次报工数量') {
          // fill 可以绕过遮挡。主管实际要能点中下一道工序，而且上一行两个人的数量要保留。
          const quantity = tab.locator(current.selector)
          await tab.locator('.wr-report-quantity-popover:visible').waitFor({state:'hidden'})
          assert.equal(await tab.getByRole('textbox',{name:'填写员工报工数量'}).inputValue(), '8,4')
          await quantity.click({timeout:6000})
          await tab.keyboard.type(value)
          assert.equal(await quantity.inputValue(), value)
        } else await target.fill(value)
      }
      if(await panel.locator('.ack:not([hidden]):visible').count()) await panel.locator('.ack:not([hidden]):visible').click()
    }else{ await target.click({timeout:12000}) }
  }
  throw Error('操作超时：'+name+'；页面：'+(await tab.locator('body').innerText()).slice(-1500))
}
// 从当前独立副本读取业务单据，用于核实自动处理及重复请求的实际效果。
function readPracticeResults(dbName) {
  const queries = {
    wages: 'SELECT s.status, e.employee_code FROM workshop_wage_scheme s LEFT JOIN employee e ON e.id=s.approved_by_employee_id ORDER BY s.id',
    issues: 'SELECT i.status, e.employee_code FROM material_issue i LEFT JOIN employee e ON e.id=i.issued_by_employee_id ORDER BY i.id',
    semi: 'SELECT r.status, e.employee_code FROM inventory_internal_semi_receipt r LEFT JOIN employee e ON e.id=r.confirmed_by_employee_id ORDER BY r.id',
    finished: 'SELECT r.status, e.employee_code FROM inventory_finished_goods_receipt r LEFT JOIN employee e ON e.id=r.confirmed_by_employee_id ORDER BY r.id',
    submissions: 'SELECT p.id, e.employee_code, p.quantity, p.report_id FROM workshop_pending_work_report p JOIN employee e ON e.id=p.employee_id ORDER BY p.id',
    inventory: 'SELECT (SELECT count(*) FROM inventory_material_stock_movement),(SELECT count(*) FROM inventory_semi_finished_stock_movement),(SELECT count(*) FROM inventory_public_stock_movement)',
    issueLines: 'SELECT i.remark, l.line_type, l.issued_quantity, EXISTS(SELECT 1 FROM workshop_wage_scheme_line w WHERE w.bom_component_identity_snapshot=r.component_identity) FROM material_issue_line l JOIN material_issue i ON l.issue_id=i.id LEFT JOIN material_issue_order_requirement r ON l.requirement_id=r.id ORDER BY l.id',
    preparedSemiStock: "SELECT b.id,b.quantity FROM inventory_public_stock_balance b WHERE EXISTS(SELECT 1 FROM inventory_public_stock_movement m JOIN inventory_internal_semi_receipt r ON m.source_id=r.id WHERE m.balance_id=b.id AND m.source_type='INTERNAL_SEMI_RECEIPT' AND r.remark='练习备料：上游车间交仓') ORDER BY b.id",
  }
  return JSON.parse(python([
    'import json', 'from apps.workshop_reporting.training_database import private_connection',
    'queries=' + JSON.stringify(queries),
    'with private_connection(' + JSON.stringify(dbName) + ') as db:',
    ' print(json.dumps({k:db.execute(v).fetchall() for k,v in queries.items()},default=str))',
  ].join('\n')))
}

function assertPracticeResults(name, state) {
  const transitions = {
    wage: [state.wages,'APPROVED','TRAIN-APPROVER'], 'cutting-wage': [state.wages,'APPROVED','TRAIN-APPROVER'],
    issue: [state.issues,'ISSUED','TRAIN-WAREHOUSE'], semi: [state.semi,'CONFIRMED','TRAIN-WAREHOUSE'],
    'cutting-receipt': [state.semi,'CONFIRMED','TRAIN-WAREHOUSE'], finished: [state.finished,'CONFIRMED','TRAIN-WAREHOUSE'],
  }
  if (name in transitions) {
    const [rows,status,actor] = transitions[name]
    assert.ok(rows.length && rows.every(row => row[0]===status && row[1]===actor),name+' 发起的单据应该已由对应练习角色处理')
  }
  if (name==='issue' && workshop!=='METAL') {
    assert.ok(state.issueLines.length && state.issueLines.every(([,kind,qty]) => kind==='SEMI' && qty>0), '这次实际出库的应为半成品')
    assert.ok(state.preparedSemiStock.length, '练习上游交仓应产生真实公共库存流水')
  }
  if (workshop==='METAL' && device==='desktop' && (name==='issue' || name==='semi')) {
    assert.ok(state.issueLines.some(([remark,kind,qty,priced]) => remark!=='练习入库备料' && kind==='RAW' && qty>0 && !priced),
      '主管实际领取的原管应该与自主定价的管件不同')
    if (name==='semi') assert.ok(state.issueLines.some(([remark,,qty,priced]) => remark==='练习入库备料' && qty>0 && priced),
      '入库练习应已为已定价的管件备料')
  }
  if (name==='assign' || name==='review') {
    assert.ok(state.submissions.length && state.submissions.every(([,employee,quantity,report]) =>
      employee.startsWith('TRAIN-'+workshop+'-') && quantity > 0 && (name==='assign' ? report===null : report!==null)),
    name==='assign' ? '派工后员工应已填量，等待主管本人核实' : '只有主管提交后才关联正式练习报工单')
    if (workshop==='ASSEMBLY') {
      assert.deepEqual([...new Set(state.submissions.map(row=>row[1]))].sort(),['TRAIN-ASSEMBLY-A','TRAIN-ASSEMBLY-B'],
        '装配同一工序的两位员工都应产生独立的填报明细')
    }
  }
}

async function repeatCompletion(tab, body) {
  return tab.evaluate(async payload => {
    const ctx = window.__HQ_TRAINING__
    const cookie = document.cookie.split('; ').find(part => part.startsWith(ctx.csrfCookieName+'='))
    const token = cookie && cookie.slice(ctx.csrfCookieName.length+1)
    const response = await fetch('/__training__/complete/', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token },
      body: JSON.stringify(payload),
    })
    return response.status
  }, body)
}

async function main(){
  const seat=createPreview()
  console.log('登记本次验收临时库，结束后按库名和标签清理',seat.db)
  let browser
  try {
    browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true})
    const tab=await browser.newPage({viewport:device==='desktop'?{width:1360,height:850}:{width:390,height:844}})
    const forbiddenPaths = [], completions = new Map(), preparations = []
    tab.on('request', request => {
      const path = new URL(request.url()).pathname
      if (['/__training__/role/','/__training__/handoff','/api/workshop-training/employee-punch/','/m/attendance/punch'].includes(path)) forbiddenPaths.push(path)
      if (path==='/__training__/prepare/' && request.method()==='POST') preparations.push(request.postDataJSON().id)
      if (path==='/__training__/complete/' && request.method()==='POST') {
        const body=request.postDataJSON()
        completions.set(body.id,body)
      }
    })
    tab.on('response',r=>{if(!new URL(r.url()).pathname.includes('assets/')) console.log('HTTP',r.status(),new URL(r.url()).pathname)})
    tab.on('requestfailed',r=>console.log('网络',r.failure()?.errorText,new URL(r.url()).pathname))
    tab.on('pageerror',e=>console.log('页面错误',e.message))
    await tab.goto(seat.url)
    await beginLesson(tab,'wage')
    await checkSpotlight(tab)
    assert.match(await tab.locator('#hq-coach .coach-simulation').innerText(), /模拟.*练习副本.*正式/)
    if (only.includes('--coach-layout')) {
      if (device === 'mobile') {
        await tab.setViewportSize({ width: 360, height: 640 })
        await checkCoachLayout(tab)
        await tab.setViewportSize({ width: 390, height: 844 })
      }
      await course(tab, 'wage', true)
      return
    }
    await tab.locator('#hq-coach header button').click()
    const menuNames=await tab.locator('#hq-coach-menu [data-course-id]').evaluateAll(items=>items.map(item=>item.dataset.courseId))
    assert.ok(!menuNames.includes('employee'),'主管菜单不应再要求练习员工下班打卡')
    const names=only.length?only:menuNames
    await tab.getByRole('button',{name:'回到当前页'}).click()
    let active = menuNames[0]
    for (const [index, name] of names.entries()) {
      if(index) await beginLesson(tab,active)
      if (only.length && name !== active) {
        await tab.locator('#hq-coach header button').click()
        await tab.locator('#hq-coach-menu button[data-course-id='+JSON.stringify(name)+']').click()
        await beginLesson(tab,name)
      }
      if ((name==='issue' && workshop!=='METAL') || (name==='semi' && workshop==='METAL' && device==='desktop')) {
        const firstStep = tab.locator('#hq-coach').filter({has: tab.getByRole('heading',{name:name==='issue'?'生产领料':'半成品入库',exact:true})})
          .locator('strong').filter({hasText:/任务单|搜索框/})
        await firstStep.waitFor({timeout:30000})
        const prepared = readPracticeResults(seat.db)
        if (name==='issue') assert.ok(prepared.preparedSemiStock.some(([,qty])=>qty>0), '进入领料时应有上游交仓的可领库存')
        else {
          assert.equal(prepared.semi.length,0, '准备入库时，交仓单应留给主管自己提交')
          assert.ok(prepared.issueLines.some(([remark,,qty,priced])=>remark==='练习入库备料' && qty>0 && priced),'错配的原管领料应已补好')
        }
        await tab.reload()
        await firstStep.waitFor({timeout:30000})
        assert.deepEqual(readPracticeResults(seat.db),prepared, '刷新练习不能增加领料、交仓单、库存余额或流水')
      }
      await course(tab,name)
      active = await (await tab.waitForFunction(menuIds => {
        const ctx = window.__HQ_TRAINING__
        const panel = document.querySelector('#hq-coach')
        if (!ctx || !panel || document.querySelector('#hq-coach-menu:popover-open')) return false
        const next = menuIds.find(id => !ctx.completed.includes(id))
        if (!next) return panel.querySelector('h2').innerText === '练习完成' &&
          panel.querySelector('strong').innerText.includes('本车间的操作已全部练完') &&
          !panel.querySelector('.ack:not([hidden]),header button:not([hidden])') && { id: null }
        const state = JSON.parse(sessionStorage.getItem('hq-real-tour-'+ctx.nonce) || 'null')
        const intro = document.querySelector('dialog#hq-coach-intro:modal')
        const title = next === 'cutting-receipt' ? '裁剪报工' : state?.title
        return state?.id === next && intro?.querySelector('h2').innerText === title &&
          !document.querySelector('[data-hq-focus="true"]') && { id: next }
      }, menuNames, {timeout: 30000})).evaluate(value => value.id)
      console.log(active ? '自动进入 '+active : '全部练习已完成')
      if (active==='issue' && name==='wage') assert.ok(!preparations.includes('issue'),'领料开场未确认时不能提前备料')
      assert.deepEqual(forbiddenPaths,[], '练习不能让主管进入其他角色的操作页面')
      const results = readPracticeResults(seat.db)
      assertPracticeResults(name, results)
      if (['wage', 'issue', 'assign', 'semi', 'finished'].includes(name)) {
        const body = completions.get(name)
        assert.ok(body, '应观察到练习自动处理请求')
        if (name!=='assign') assert.match(body.object_id, /^[0-9a-f]{8}-[0-9a-f-]{27}$/i)
        if (name==='issue' && completions.has('wage')) {
          const mismatch = { ...body, object_id: completions.get('wage').object_id }
          assert.ok([400,403,404,409].includes(await repeatCompletion(tab,mismatch)), '领料课程不能把工价单号当作出库凭据')
        }
        assert.equal(await repeatCompletion(tab,body),200, '同一单据和课程重复提交应成功且不重复办理')
        if (name==='wage' || name==='assign') {
          await tab.reload()
          await tab.waitForFunction(() => window.__HQ_TRAINING__?.role==='director' && document.querySelector('#hq-coach-intro:modal'))
        }
        assert.deepEqual(readPracticeResults(seat.db),results, '刷新或重复请求不应产生额外库存流水、单据或员工填报')
      }
      console.log('浏览器完成',name)
      if (workshop==='METAL' && name==='wage') {
        const result = python([
          'from apps.workshop_reporting.training_database import private_connection',
          'with private_connection(' + JSON.stringify(seat.db) + ') as db:',
          ' rows = db.execute("SELECT s.status,l.operation_name_snapshot,l.bom_component_identity_snapshot,l.declared_price FROM workshop_wage_scheme s JOIN workshop_wage_scheme_line l ON l.scheme_id=s.id ORDER BY l.declared_price").fetchall()',
          ' assert len(rows)==2 and all(x[0]=="APPROVED" and x[1]!="割管" for x in rows), rows',
          ' assert len(set(x[2] for x in rows))==2 and len(set(x[1] for x in rows))==2, rows',
          ' assert [float(x[3]) for x in rows]==[0.60,0.80], rows',
          ' print("已核对两支管件两道工序的批准工价")',
        ].join('\n'))
        console.log(result)
      }
    }
  } finally {
    if (browser) await browser.close()
    assert.match(seat.db,new RegExp('^haiqu_training_26170_preview_'+workshop.toLowerCase()+'_(?:[a-f0-9]{12}|[0-9]{10}_[a-f0-9]{8})$'))
    python(['from apps.workshop_reporting.training_database import private_connection,drop_owned','with private_connection("postgres") as db:',' drop_owned(db,"'+seat.db+'")'].join('\n'))
    console.log('已清理本次管理员预览库',seat.db)
  }
}
main().catch(error=>{console.error(error.message.replace(/ticket=[^\s\u001b]+/g,'ticket=***'));process.exitCode=1})
